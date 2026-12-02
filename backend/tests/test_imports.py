import json
import threading
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from app.classification.rules import reapply_rules
from app.core.clock import FixedClock, get_clock, set_clock
from app.core.database import get_engine, get_session_factory, reset_engine
from app.imports.service import commit_batch
from app.models.ledger import Transaction
from app.services.seed import category_key


@pytest.fixture
def today(database_url: str) -> None:
    del database_url
    set_clock(FixedClock(datetime(2026, 12, 1, 2, 0, tzinfo=timezone.utc)))


def _account(client: TestClient, opening_date: str = "2026-07-31") -> str:
    response = client.post(
        "/api/v1/accounts",
        json={
            "name": "Import Bank",
            "type": "bank",
            "opening_balance_cents": 0,
            "opening_balance_date": opening_date,
        },
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _preview(client: TestClient, account_id: str, csv_text: str, filename: str = "bill.csv") -> dict[str, object]:
    response = client.post(
        "/api/v1/imports/preview",
        data={
            "account_id": account_id,
            "date_column": "date",
            "description_column": "description",
            "amount_column": "amount",
            "merchant_column": "merchant",
            "external_id_column": "external_id",
            "kind_column": "kind",
            "refund_reference_column": "refund_reference",
        },
        files={"file": (filename, csv_text.encode("utf-8"), "text/csv")},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert isinstance(body, dict)
    return body


def _count(client: TestClient) -> int:
    return int(client.get("/api/v1/transactions?page_size=1").json()["total"])


def test_imp01_invalid_rows_do_not_block_valid_rows(client: TestClient, today: None) -> None:
    del today
    account_id = _account(client)
    before = _count(client)
    preview = _preview(
        client,
        account_id,
        "\n".join(
            [
                "date,description,merchant,amount,external_id,kind,refund_reference",
                "2026-09-01,Lunch,Campus Cafe,-85.00,V1,expense,",
                "bad-date,Broken,Cafe,-10.00,V2,expense,",
                "2026-09-03,Groceries,Wellcome,-32.05,V3,expense,",
            ]
        ),
    )
    assert preview["commit_eligible"] is True
    assert preview["invalid_rows"] == 1
    assert _count(client) == before
    committed = client.post(f"/api/v1/imports/{preview['id']}/commit", json={"confirm": True})
    assert committed.status_code == 200, committed.text
    body = committed.json()
    assert body["inserted"] == 2
    assert body["invalid"] == 1
    assert body["total"] == body["inserted"] + body["excluded"] + body["invalid"]
    assert _count(client) == before + 2
    balance = client.get("/api/v1/accounts").json()["tracked_balance_cents"]
    assert balance == -8500 + -3205


def test_ut10_and_restart_replay_are_idempotent(client: TestClient, today: None) -> None:
    del today
    account_id = _account(client)
    preview = _preview(
        client,
        account_id,
        "date,description,merchant,amount,external_id,kind,refund_reference\n2026-09-04,MTR fare,MTR,-45.00,ONCE,expense,\n",
    )
    first = client.post(f"/api/v1/imports/{preview['id']}/commit", json={"confirm": True})
    second = client.post(f"/api/v1/imports/{preview['id']}/commit", json={"confirm": True})
    assert first.json() == second.json()
    assert _count(client) == 1
    reset_engine()
    from app.main import create_app

    with TestClient(create_app()) as restarted:
        third = restarted.post(f"/api/v1/imports/{preview['id']}/commit", json={"confirm": True})
        assert third.status_code == 200
        assert third.json() == first.json()
        assert int(restarted.get("/api/v1/transactions?page_size=1").json()["total"]) == 1
    stored = restarted_raw = get_session_factory()()
    try:
        batch_raw = stored.execute(text("SELECT raw_data_json FROM import_rows")).scalar_one()
    finally:
        stored.close()
    assert batch_raw is None
    del restarted_raw


def test_ut11_and_imp03_duplicates_and_reupload_warning(client: TestClient, today: None) -> None:
    del today
    account_id = _account(client)
    first = _preview(
        client,
        account_id,
        "date,description,merchant,amount,external_id,kind,refund_reference\n2026-09-05,Lunch,Campus Cafe,-20.00,SAME,expense,\n",
    )
    assert client.post(f"/api/v1/imports/{first['id']}/commit", json={"confirm": True}).status_code == 200
    second = _preview(
        client,
        account_id,
        "\n".join(
            [
                "date,description,merchant,amount,external_id,kind,refund_reference",
                "2026-09-06,Books,Shop,-30.00,NEW,expense,",
                "2026-09-05,Lunch,Campus Cafe,-20.00,SAME,expense,",
                "2026-09-05,Lunch,Campus Cafe,-20.00,OTHER,expense,",
            ]
        ),
    )
    assert second["reupload_warning"] is False
    replay = _preview(
        client,
        account_id,
        "date,description,merchant,amount,external_id,kind,refund_reference\n2026-09-05,Lunch,Campus Cafe,-20.00,SAME,expense,\n",
    )
    assert replay["reupload_warning"] is True
    assert second["commit_eligible"] is False
    assert second["unresolved_duplicate_count"] >= 1
    blocked = client.post(f"/api/v1/imports/{second['id']}/commit", json={"confirm": True})
    assert blocked.status_code == 409
    duplicate_rows = [row for row in client.get(f"/api/v1/imports/{second['id']}?page_size=100").json()["rows"] if row["review_state"] == "possible_duplicate"]
    for row in duplicate_rows:
        patched = client.patch(
            f"/api/v1/imports/{second['id']}/rows/{row['id']}",
            json={"duplicate_decision": "exclude"},
        )
        assert patched.status_code == 200
    strong = [row for row in client.get(f"/api/v1/imports/{second['id']}?page_size=100").json()["rows"] if "EXTERNAL_ID_CONFLICT" in row["error_codes"]]
    assert strong
    forced = client.patch(
        f"/api/v1/imports/{second['id']}/rows/{strong[0]['id']}",
        json={"included": True},
    )
    assert forced.status_code == 400
    committed = client.post(f"/api/v1/imports/{second['id']}/commit", json={"confirm": True})
    assert committed.status_code == 200, committed.text
    assert committed.json()["inserted"] == 1
    descriptions = [item["description"] for item in client.get("/api/v1/transactions?page_size=100").json()["items"]]
    assert descriptions.count("Lunch") == 1


def test_imp02_concurrent_commit_inserts_once(client: TestClient, today: None) -> None:
    del today
    account_id = _account(client)
    preview = _preview(
        client,
        account_id,
        "date,description,merchant,amount,external_id,kind,refund_reference\n2026-09-08,Coffee,Starbucks,-42.00,CONC,expense,\n",
    )
    barrier = threading.Barrier(2)
    results: list[object] = []

    def worker() -> None:
        session = get_session_factory()()
        try:
            barrier.wait(timeout=5)
            payload = commit_batch(session, str(preview["id"]), get_clock(), confirm=True)
            session.commit()
            results.append(payload)
        except Exception as exc:  # pragma: no cover - assertion below explains the failure
            session.rollback()
            results.append(exc)
        finally:
            session.close()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(results) == 2
    assert all(isinstance(item, dict) for item in results)
    assert results[0] == results[1]
    assert _count(client) == 1


def test_imp04_same_batch_refund_and_rollback(client: TestClient, today: None) -> None:
    del today
    account_id = _account(client)
    good = _preview(
        client,
        account_id,
        "\n".join(
            [
                "date,description,merchant,amount,external_id,kind,refund_reference",
                "2026-09-10,Lunch,Campus Cafe,-100.00,E1,expense,",
                "2026-09-11,Refund lunch,Campus Cafe,30.00,E2,refund,E1",
            ]
        ),
    )
    assert good["commit_eligible"] is True
    committed = client.post(f"/api/v1/imports/{good['id']}/commit", json={"confirm": True})
    assert committed.status_code == 200, committed.text
    assert committed.json()["inserted"] == 2
    refund = next(item for item in client.get("/api/v1/transactions?kind=refund").json()["items"])
    expense = next(item for item in client.get("/api/v1/transactions?kind=expense").json()["items"])
    assert refund["original_transaction_id"] == expense["id"]
    assert refund["category_id"] == expense["category_id"]
    bad = _preview(
        client,
        account_id,
        "\n".join(
            [
                "date,description,merchant,amount,external_id,kind,refund_reference",
                "2026-09-12,Dinner,Campus Cafe,-40.00,E3,expense,",
                "2026-09-13,Too much,Campus Cafe,80.00,E4,refund,E3",
            ]
        ),
    )
    before = _count(client)
    rejected = client.post(f"/api/v1/imports/{bad['id']}/commit", json={"confirm": True})
    assert rejected.status_code == 409
    assert rejected.json()["error"]["details"]["conflicts"]
    assert _count(client) == before
    refreshed = client.post(f"/api/v1/imports/{bad['id']}/revalidate")
    assert refreshed.status_code == 200
    again = client.post(f"/api/v1/imports/{bad['id']}/commit", json={"confirm": True})
    assert again.status_code == 409
    assert _count(client) == before


def test_imp05_unconfirmed_transfer_can_be_excluded_and_posted_manually(client: TestClient, today: None) -> None:
    del today
    first = _account(client)
    second = client.post(
        "/api/v1/accounts",
        json={"name": "Cash", "type": "cash", "opening_balance_cents": 0, "opening_balance_date": "2026-07-31"},
    ).json()["id"]
    preview = _preview(
        client,
        first,
        "\n".join(
            [
                "date,description,merchant,amount,external_id,kind,refund_reference",
                "2026-09-15,Bus,MTR,-12.00,T1,expense,",
                "2026-09-16,Move funds,Bank,500.00,T2,transfer,",
            ]
        ),
    )
    assert preview["commit_eligible"] is False
    assert preview["unresolved_type_count"] >= 1
    blocked = client.post(f"/api/v1/imports/{preview['id']}/commit", json={"confirm": True})
    assert blocked.status_code == 409
    transfer_row = next(row for row in client.get(f"/api/v1/imports/{preview['id']}?page_size=20").json()["rows"] if row["suggested_kind"] == "transfer")
    excluded = client.patch(
        f"/api/v1/imports/{preview['id']}/rows/{transfer_row['id']}",
        json={"included": False},
    )
    assert excluded.json()["commit_eligible"] is True
    assert client.post(f"/api/v1/imports/{preview['id']}/commit", json={"confirm": True}).status_code == 200
    manual = client.post(
        "/api/v1/transfers",
        json={
            "from_account_id": first,
            "to_account_id": second,
            "transacted_on": "2026-09-16",
            "amount_cents": 50000,
            "description": "Move funds",
        },
    )
    assert manual.status_code == 201, manual.text


def test_imp06_cancel_and_expiry(client: TestClient, today: None) -> None:
    del today
    account_id = _account(client)
    preview = _preview(
        client,
        account_id,
        "date,description,merchant,amount,external_id,kind,refund_reference\n2026-09-18,Lunch,Campus Cafe,-10.00,C1,expense,\n",
    )
    cancelled = client.post(f"/api/v1/imports/{preview['id']}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["rows"][0]["raw_data"] is None
    assert client.post(f"/api/v1/imports/{preview['id']}/commit", json={"confirm": True}).status_code == 409
    expiring = _preview(
        client,
        account_id,
        "date,description,merchant,amount,external_id,kind,refund_reference\n2026-09-19,Lunch,Campus Cafe,-11.00,C2,expense,\n",
    )
    set_clock(FixedClock(datetime(2026, 12, 3, 2, 0, tzinfo=timezone.utc)))
    assert client.post(f"/api/v1/imports/{expiring['id']}/commit", json={"confirm": True}).status_code == 409


def test_unresolved_issue_on_a_later_page_blocks_commit(client: TestClient, today: None) -> None:
    del today
    account_id = _account(client)
    lines = ["date,description,merchant,amount,external_id,kind,refund_reference"]
    for index in range(1, 22):
        lines.append(f"2026-09-{index:02d},Item {index},Shop,-{index}.00,P{index},expense,")
    lines.append("2026-09-22,Move funds,Bank,80.00,P22,transfer,")
    preview = _preview(client, account_id, "\n".join(lines) + "\n")
    page = client.get(f"/api/v1/imports/{preview['id']}?page=1&page_size=20")
    assert page.status_code == 200
    assert page.json()["commit_eligible"] is False
    assert page.json()["unresolved_type_count"] >= 1
    assert all(row["row_no"] <= 21 for row in page.json()["rows"])


def test_ut13_manual_classification_survives_rules(client: TestClient, today: None) -> None:
    del today
    account_id = _account(client)
    created = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "transacted_on": "2026-09-20",
            "kind": "expense",
            "amount_cents": -4500,
            "description": "MTR fare",
            "merchant": "MTR",
            "category_id": category_key("expense", "Dining"),
        },
    )
    assert created.status_code == 201, created.text
    session = get_session_factory()()
    try:
        transaction = session.get(Transaction, created.json()["id"])
        assert transaction is not None
        reapply_rules(session, transaction)
        session.commit()
        assert transaction.category_id == category_key("expense", "Dining")
        assert transaction.classification_source == "manual"
    finally:
        session.close()


def test_uncategorized_fallback_for_both_directions(client: TestClient, today: None) -> None:
    del today
    account_id = _account(client)
    preview = _preview(
        client,
        account_id,
        "\n".join(
            [
                "date,description,merchant,amount,external_id,kind,refund_reference",
                "2026-09-21,Mystery kiosk,Unknown Kiosk,-15.00,U1,expense,",
                "2026-09-22,Mystery bonus,Unknown Patron,40.00,U2,income,",
            ]
        ),
    )
    committed = client.post(f"/api/v1/imports/{preview['id']}/commit", json={"confirm": True})
    assert committed.status_code == 200, committed.text
    items = client.get("/api/v1/transactions?page_size=20").json()["items"]
    by_external = {item["external_id"]: item for item in items}
    assert by_external["U1"]["category_id"] == category_key("expense", "Uncategorized")
    assert by_external["U2"]["category_id"] == category_key("income", "Uncategorized")


def _all_transactions(client: TestClient) -> list[dict[str, object]]:
    page = 1
    items: list[dict[str, object]] = []
    total = 1
    while len(items) < total:
        body = client.get(f"/api/v1/transactions?page={page}&page_size=100").json()
        total = int(body["total"])
        items.extend(body["items"])
        page += 1
    return items


def test_demo_initialize_is_clean_and_not_destructive(client: TestClient, today: None) -> None:
    del today
    refused = client.post("/api/v1/demo/initialize", json={"confirm": False})
    assert refused.status_code == 400
    created = client.post("/api/v1/demo/initialize", json={"confirm": True})
    assert created.status_code == 200, created.text
    summary = created.json()
    assert summary["inserted"] >= 200
    assert summary["invalid"] == 0
    items = _all_transactions(client)
    assert len(items) == summary["inserted"]
    assert all(str(item["transacted_on"]) < "2026-12-01" for item in items)
    accounts = client.get("/api/v1/accounts").json()
    account = accounts["accounts"][0]
    independent_balance = account["opening_balance_cents"] + sum(int(item["amount_cents"]) for item in items)
    assert account["opening_balance_cents"] == 0
    assert account["current_balance_cents"] == independent_balance
    assert accounts["tracked_balance_cents"] == independent_balance
    by_id = {str(item["id"]): item for item in items}
    refunds = [item for item in items if item["kind"] == "refund"]
    assert refunds
    cross_month = False
    for refund in refunds:
        original = by_id[str(refund["original_transaction_id"])]
        assert original["kind"] == "expense"
        assert original["account_id"] == refund["account_id"]
        assert str(refund["transacted_on"]) >= str(original["transacted_on"])
        assert refund["category_id"] == original["category_id"]
        assert int(refund["amount_cents"]) > 0
        assert int(refund["amount_cents"]) <= abs(int(original["amount_cents"]))
        if str(refund["transacted_on"])[:7] != str(original["transacted_on"])[:7]:
            cross_month = True
    assert cross_month
    assert client.post("/api/v1/demo/initialize", json={"confirm": True}).status_code == 409
    assert _count(client) == len(items)


def test_checked_in_demo_files_match_generator() -> None:
    from datetime import date
    from pathlib import Path

    from app.imports.demo import build_demo_rows, build_dirty_csv, rows_to_csv

    data = Path(__file__).resolve().parents[1] / "data"
    assert (data / "demo_transactions.csv").read_bytes() == rows_to_csv(build_demo_rows(date(2026, 12, 1), 2026))
    assert (data / "demo_transactions_dirty.csv").read_bytes() == build_dirty_csv()


def test_merchant_rule_update_disable_and_delete(client: TestClient, today: None) -> None:
    del today
    dining = category_key("expense", "Dining")
    groceries = category_key("expense", "Groceries")
    blank = client.post(
        "/api/v1/merchant-rules",
        json={"merchant_pattern": " \t ", "category_id": dining, "priority": 0},
    )
    assert blank.status_code == 400
    created = client.post(
        "/api/v1/merchant-rules",
        json={"merchant_pattern": "  Night Market  ", "category_id": dining, "priority": 5},
    )
    assert created.status_code == 201, created.text
    rule = created.json()
    assert rule["merchant_pattern"] == "night market"
    assert rule["priority"] == 5
    assert rule["is_active"] is True
    assert client.patch(f"/api/v1/merchant-rules/{rule['id']}", json={"merchant_pattern": "   "}).status_code == 400
    assert client.patch(f"/api/v1/merchant-rules/{rule['id']}", json={"category_id": "missing"}).status_code == 404
    updated = client.patch(
        f"/api/v1/merchant-rules/{rule['id']}",
        json={"merchant_pattern": "Kiosk", "category_id": groceries, "priority": 9, "is_active": False},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["merchant_pattern"] == "kiosk"
    assert updated.json()["category_id"] == groceries
    assert updated.json()["priority"] == 9
    assert updated.json()["is_active"] is False
    account_id = _account(client)
    inactive_preview = _preview(
        client,
        account_id,
        "date,description,merchant,amount\n2026-09-21,Snack,Kiosk,-15.00\n",
    )
    assert inactive_preview["rows"][0]["suggested_category_id"] == category_key("expense", "Uncategorized")
    enabled = client.patch(f"/api/v1/merchant-rules/{rule['id']}", json={"is_active": True})
    assert enabled.status_code == 200
    active_preview = _preview(
        client,
        account_id,
        "date,description,merchant,amount\n2026-09-22,Snack,Kiosk,-16.00\n",
        filename="kiosk.csv",
    )
    assert active_preview["rows"][0]["suggested_category_id"] == groceries
    assert client.delete(f"/api/v1/merchant-rules/{rule['id']}").status_code == 204
    assert client.delete(f"/api/v1/merchant-rules/{rule['id']}").status_code == 404
    assert client.get("/api/v1/merchant-rules").json() == []


def test_upgrade_existing_m1_database_adds_imports_and_uncategorized(tmp_path, monkeypatch) -> None:
    database_path = tmp_path / "legacy.db"
    monkeypatch.setenv("FINPILOT_DATABASE_URL", f"sqlite:///{database_path}")
    from alembic import command
    from alembic.config import Config
    from app.core.config import get_settings

    get_settings.cache_clear()
    engine = get_engine()
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"
            )
        )
        connection.execute(text("INSERT INTO alembic_version (version_num) VALUES ('0002_ledger')"))
        connection.execute(
            text(
                "CREATE TABLE users (id VARCHAR(64) PRIMARY KEY, display_name VARCHAR(80) NOT NULL, "
                "currency VARCHAR(3) NOT NULL, timezone VARCHAR(64) NOT NULL, created_at DATETIME NOT NULL)"
            )
        )
        connection.execute(
            text(
                "CREATE TABLE categories (id VARCHAR(64) PRIMARY KEY, user_id VARCHAR(64) NOT NULL, "
                "name VARCHAR(80) NOT NULL, direction VARCHAR(16) NOT NULL, is_system BOOLEAN NOT NULL, is_active BOOLEAN NOT NULL)"
            )
        )
        connection.execute(
            text(
                "CREATE TABLE accounts (id VARCHAR(64) PRIMARY KEY, user_id VARCHAR(64) NOT NULL, name VARCHAR(80) NOT NULL, "
                "type VARCHAR(16) NOT NULL, opening_balance_cents BIGINT NOT NULL, opening_balance_date DATE NOT NULL, "
                "is_active BOOLEAN NOT NULL, created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL)"
            )
        )
        connection.execute(
            text(
                "CREATE TABLE transactions (id VARCHAR(64) PRIMARY KEY, user_id VARCHAR(64) NOT NULL, account_id VARCHAR(64) NOT NULL, "
                "transacted_on DATE NOT NULL, kind VARCHAR(16) NOT NULL, amount_cents BIGINT NOT NULL, merchant VARCHAR(120), "
                "description TEXT NOT NULL, category_id VARCHAR(64), classification_source VARCHAR(32) NOT NULL, "
                "review_status VARCHAR(32) NOT NULL, original_transaction_id VARCHAR(64), transfer_group_id VARCHAR(64), "
                "external_id VARCHAR(120), source VARCHAR(16) NOT NULL, created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO users (id, display_name, currency, timezone, created_at) "
                "VALUES ('default-user', 'Demo User', 'HKD', 'Asia/Hong_Kong', '2026-01-01T00:00:00')"
            )
        )
    reset_engine()
    command.upgrade(Config("alembic.ini"), "head")
    engine = get_engine()
    with engine.connect() as connection:
        version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        columns = {row[1] for row in connection.execute(text("PRAGMA table_info(transactions)"))}
        income = connection.execute(
            text("SELECT 1 FROM categories WHERE name = 'Uncategorized' AND direction = 'income'")
        ).first()
        expense = connection.execute(
            text("SELECT 1 FROM categories WHERE name = 'Uncategorized' AND direction = 'expense'")
        ).first()
        tables = {row[0] for row in connection.execute(text("SELECT name FROM sqlite_master WHERE type = 'table'"))}
    assert version == "0006_agent"
    assert "import_row_id" in columns
    assert income is not None and expense is not None
    assert {"import_batches", "import_rows", "merchant_rules", "agent_sessions"} <= tables
    get_settings.cache_clear()
    reset_engine()
