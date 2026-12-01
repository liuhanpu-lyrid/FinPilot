from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.core.clock import FixedClock, set_clock


@pytest.fixture
def today(database_url: str) -> None:
    del database_url
    set_clock(FixedClock(datetime(2026, 12, 1, 2, 0, tzinfo=timezone.utc)))


def _account(client: TestClient, name: str, opening_date: str) -> str:
    response = client.post(
        "/api/v1/accounts",
        json={
            "name": name,
            "type": "bank",
            "opening_balance_cents": 0,
            "opening_balance_date": opening_date,
        },
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def test_cov01_confirmation_rules_for_complete_and_partial_months(client: TestClient, today: None) -> None:
    del today
    full = _account(client, "Full", "2026-07-31")
    partial = _account(client, "Partial", "2026-09-15")
    current = client.put(f"/api/v1/coverage/{full}/2026-12", json={"status": "confirmed"})
    assert current.status_code == 400
    mid = client.put(f"/api/v1/coverage/{partial}/2026-09", json={"status": "confirmed"})
    assert mid.status_code == 400
    unconfirmed = client.get("/api/v1/coverage?month=2026-08").json()
    assert unconfirmed["month_ended"] is True
    assert unconfirmed["qualified"] is False
    confirmed = client.put(f"/api/v1/coverage/{full}/2026-08", json={"status": "confirmed"})
    assert confirmed.status_code == 200, confirmed.text
    report = confirmed.json()
    applicable = {item["account_id"]: item for item in report["applicable"]}
    assert applicable[full]["status"] == "confirmed"
    assert report["qualified"] is True
    assert any(item["account_id"] == partial and item["reason"] == "not_open" for item in report["not_applicable"])
    zero = client.get("/api/v1/dashboard/overview?month=2026-08").json()
    assert zero["income_cents"] == 0
    assert zero["coverage"]["qualified"] is True


def test_cov02_ledger_changes_require_reconfirmation(client: TestClient, today: None) -> None:
    del today
    account_id = _account(client, "Editable", "2026-08-31")
    created = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "transacted_on": "2026-09-10",
            "kind": "expense",
            "amount_cents": -1000,
            "description": "Bus",
            "category_id": "cat-expense-transportation",
        },
    )
    assert created.status_code == 201, created.text
    transaction_id = created.json()["id"]
    confirmed = client.put(f"/api/v1/coverage/{account_id}/2026-09", json={"status": "confirmed"})
    assert confirmed.json()["qualified"] is True
    edited = client.patch(f"/api/v1/transactions/{transaction_id}", json={"description": "Bus fare"})
    assert edited.status_code == 200, edited.text
    after_edit = client.get("/api/v1/coverage?month=2026-09").json()
    assert after_edit["applicable"][0]["status"] == "unconfirmed"
    assert after_edit["qualified"] is False
    client.put(f"/api/v1/coverage/{account_id}/2026-09", json={"status": "confirmed"})
    deleted = client.delete(f"/api/v1/transactions/{transaction_id}")
    assert deleted.status_code == 204, deleted.text
    assert client.get("/api/v1/coverage?month=2026-09").json()["qualified"] is False

    client.put(f"/api/v1/coverage/{account_id}/2026-09", json={"status": "confirmed"})
    client.put(f"/api/v1/coverage/{account_id}/2026-10", json={"status": "confirmed"})
    baseline = client.patch(
        f"/api/v1/accounts/{account_id}",
        json={"opening_balance_cents": 500},
    )
    assert baseline.status_code == 200, baseline.text
    assert client.get("/api/v1/coverage?month=2026-09").json()["qualified"] is False
    assert client.get("/api/v1/coverage?month=2026-10").json()["qualified"] is False


def test_date_and_opening_date_changes_invalidate_every_affected_month(client: TestClient, today: None) -> None:
    del today
    account_id = _account(client, "Dated", "2026-08-31")
    created = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "transacted_on": "2026-09-10",
            "kind": "expense",
            "amount_cents": -1000,
            "description": "Bus",
            "category_id": "cat-expense-transportation",
        },
    )
    assert created.status_code == 201, created.text
    transaction_id = created.json()["id"]
    assert client.put(f"/api/v1/coverage/{account_id}/2026-09", json={"status": "confirmed"}).status_code == 200
    assert client.put(f"/api/v1/coverage/{account_id}/2026-10", json={"status": "confirmed"}).status_code == 200
    moved = client.patch(f"/api/v1/transactions/{transaction_id}", json={"transacted_on": "2026-10-10"})
    assert moved.status_code == 200, moved.text
    assert client.get("/api/v1/coverage?month=2026-09").json()["qualified"] is False
    assert client.get("/api/v1/coverage?month=2026-10").json()["qualified"] is False
    assert client.put(f"/api/v1/coverage/{account_id}/2026-10", json={"status": "confirmed"}).status_code == 200
    dated = client.patch(f"/api/v1/accounts/{account_id}", json={"opening_balance_date": "2026-08-01"})
    assert dated.status_code == 200, dated.text
    assert client.get("/api/v1/coverage?month=2026-10").json()["qualified"] is False


def test_import_invalidates_confirmed_month_and_demo_confirms_elapsed_months(client: TestClient, today: None) -> None:
    del today
    account_id = _account(client, "Import Cover", "2026-08-31")
    client.put(f"/api/v1/coverage/{account_id}/2026-09", json={"status": "confirmed"})
    preview = client.post(
        "/api/v1/imports/preview",
        data={
            "account_id": account_id,
            "date_column": "date",
            "description_column": "description",
            "amount_column": "amount",
        },
        files={"file": ("one.csv", b"date,description,amount\n2026-09-12,Snack,-8.00\n", "text/csv")},
    )
    assert preview.status_code == 201, preview.text
    committed = client.post(f"/api/v1/imports/{preview.json()['id']}/commit", json={"confirm": True})
    assert committed.status_code == 200, committed.text
    assert client.get("/api/v1/coverage?month=2026-09").json()["qualified"] is False

    client.delete(f"/api/v1/transactions/{client.get('/api/v1/transactions?page_size=1').json()['items'][0]['id']}")
    initialized = client.post("/api/v1/demo/initialize", json={"confirm": True})
    assert initialized.status_code == 200, initialized.text
    august = client.get("/api/v1/coverage?month=2026-08").json()
    assert august["qualified"] is True
    december = client.get("/api/v1/coverage?month=2026-12").json()
    assert december["month_ended"] is False
    assert december["qualified"] is False
    assert client.post("/api/v1/demo/initialize", json={"confirm": True}).status_code == 409
