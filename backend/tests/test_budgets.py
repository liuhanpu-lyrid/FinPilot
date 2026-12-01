from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.core.clock import FixedClock, set_clock
from app.services.seed import category_key


@pytest.fixture
def today(database_url: str) -> None:
    del database_url
    set_clock(FixedClock(datetime(2026, 12, 1, 2, 0, tzinfo=timezone.utc)))


def _account(client: TestClient) -> str:
    response = client.post(
        "/api/v1/accounts",
        json={
            "name": "Budget Bank",
            "type": "bank",
            "opening_balance_cents": 0,
            "opening_balance_date": "2026-08-31",
        },
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _spend(client: TestClient, account_id: str, amount_cents: int) -> str:
    response = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "transacted_on": "2026-10-05",
            "kind": "expense",
            "amount_cents": amount_cents,
            "description": "Dining",
            "category_id": category_key("expense", "Dining"),
        },
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def test_budget_thresholds_and_signed_remaining(client: TestClient, today: None) -> None:
    del today
    account_id = _account(client)
    dining = category_key("expense", "Dining")
    income = category_key("income", "Salary")
    rejected = client.put(f"/api/v1/budgets/2026-10/{income}", json={"limit_cents": 100000})
    assert rejected.status_code == 400
    saved = client.put(f"/api/v1/budgets/2026-10/{dining}", json={"limit_cents": 100000})
    assert saved.status_code == 200, saved.text
    assert saved.json()["spent_cents"] == 0
    assert saved.json()["status"] == "normal"
    assert saved.json()["usage_percent"] == "0.00"

    below = _spend(client, account_id, -79999)
    listed = client.get("/api/v1/budgets?month=2026-10").json()["items"][0]
    assert listed["spent_cents"] == 79999
    assert listed["usage_percent"] == "80.00"
    assert listed["status"] == "normal"

    edited = client.patch(
        f"/api/v1/transactions/{below}",
        json={"amount_cents": -80000},
    )
    assert edited.status_code == 200, edited.text
    exact = client.get("/api/v1/budgets?month=2026-10").json()["items"][0]
    assert exact["spent_cents"] == 80000
    assert exact["remaining_cents"] == 20000
    assert exact["usage_percent"] == "80.00"
    assert exact["status"] == "warning"

    client.patch(f"/api/v1/transactions/{below}", json={"amount_cents": -85000})
    warning = client.get("/api/v1/budgets?month=2026-10").json()["items"][0]
    assert warning["spent_cents"] == 85000
    assert warning["remaining_cents"] == 15000
    assert warning["usage_percent"] == "85.00"
    assert warning["status"] == "warning"

    client.patch(f"/api/v1/transactions/{below}", json={"amount_cents": -100000})
    limit = client.get("/api/v1/budgets?month=2026-10").json()["items"][0]
    assert limit["status"] == "at_limit"
    assert limit["remaining_cents"] == 0
    assert limit["usage_percent"] == "100.00"

    client.patch(f"/api/v1/transactions/{below}", json={"amount_cents": -120000})
    over = client.get("/api/v1/budgets?month=2026-10").json()["items"][0]
    assert over["spent_cents"] == 120000
    assert over["remaining_cents"] == -20000
    assert over["status"] == "over_budget"

    removed = client.delete(f"/api/v1/transactions/{below}")
    assert removed.status_code == 204, removed.text
    cleared = client.get("/api/v1/budgets?month=2026-10").json()["items"][0]
    assert cleared["spent_cents"] == 0
    assert cleared["status"] == "normal"


def test_import_commit_changes_budget_spent(client: TestClient, today: None) -> None:
    del today
    account_id = _account(client)
    dining = category_key("expense", "Dining")
    client.put(f"/api/v1/budgets/2026-09/{dining}", json={"limit_cents": 100000})
    preview = client.post(
        "/api/v1/imports/preview",
        data={
            "account_id": account_id,
            "date_column": "date",
            "description_column": "description",
            "amount_column": "amount",
            "merchant_column": "merchant",
            "category_column": "category",
        },
        files={
            "file": (
                "meal.csv",
                "date,description,merchant,amount,category\n2026-09-08,Lunch,Cafe,-25.00,Dining\n".encode(),
                "text/csv",
            )
        },
    )
    assert preview.status_code == 201, preview.text
    committed = client.post(f"/api/v1/imports/{preview.json()['id']}/commit", json={"confirm": True})
    assert committed.status_code == 200, committed.text
    item = client.get("/api/v1/budgets?month=2026-09").json()["items"][0]
    assert item["spent_cents"] == 2500
    assert item["status"] == "normal"
