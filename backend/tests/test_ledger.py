from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import FixedClock, set_clock
from app.core.database import reset_engine
from app.services.finance import period_totals
from app.services.seed import category_key


@pytest.fixture
def today(database_url: str) -> None:
    del database_url
    set_clock(FixedClock(datetime(2026, 10, 31, 2, 0, tzinfo=timezone.utc)))


def _category(direction: str, name: str) -> str:
    return category_key(direction, name)


def _create_account(
    client: TestClient,
    name: str,
    opening: int = 0,
    opening_date: str = "2026-08-31",
) -> str:
    response = client.post(
        "/api/v1/accounts",
        json={
            "name": name,
            "type": "bank",
            "opening_balance_cents": opening,
            "opening_balance_date": opening_date,
        },
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _post_transaction(client: TestClient, **payload: object) -> dict[str, object]:
    response = client.post("/api/v1/transactions", json=payload)
    assert response.status_code == 201, response.text
    body = response.json()
    assert isinstance(body, dict)
    return body


def test_ut14_account_balance_uses_opening_balance_and_later_transactions(
    client: TestClient, today: None
) -> None:
    del today
    account_id = _create_account(client, "Daily Bank", opening=200000)
    _post_transaction(
        client,
        account_id=account_id,
        transacted_on="2026-09-01",
        kind="income",
        amount_cents=100000,
        description="Allowance",
        category_id=_category("income", "Salary"),
    )
    _post_transaction(
        client,
        account_id=account_id,
        transacted_on="2026-09-02",
        kind="expense",
        amount_cents=-35000,
        description="Lunch",
        category_id=_category("expense", "Dining"),
    )

    listed = client.get("/api/v1/accounts")
    assert listed.status_code == 200
    body = listed.json()
    assert body["tracked_balance_cents"] == 265000
    assert body["accounts"][0]["current_balance_cents"] == 265000


def test_ut02_and_ut03_signed_period_totals(client: TestClient, today: None) -> None:
    del today
    account_id = _create_account(client, "Cash")
    _post_transaction(
        client,
        account_id=account_id,
        transacted_on="2026-09-01",
        kind="income",
        amount_cents=1_500_000,
        description="Allowance",
        category_id=_category("income", "Allowance"),
    )
    expense = _post_transaction(
        client,
        account_id=account_id,
        transacted_on="2026-09-02",
        kind="expense",
        amount_cents=-1_200_000,
        description="Rent",
        category_id=_category("expense", "Housing"),
    )
    from app.core.database import get_session_factory

    session = get_session_factory()()
    try:
        september = period_totals(
            session,
            start=__import__("datetime").date(2026, 9, 1),
            end_exclusive=__import__("datetime").date(2026, 10, 1),
        )
    finally:
        session.close()
    assert september.income_cents == 1_500_000
    assert september.gross_expense_cents == 1_200_000
    assert september.surplus_cents == 300_000

    dining = _post_transaction(
        client,
        account_id=account_id,
        transacted_on="2026-10-05",
        kind="expense",
        amount_cents=-10000,
        description="Lunch",
        category_id=_category("expense", "Dining"),
    )
    refund = _post_transaction(
        client,
        account_id=account_id,
        transacted_on="2026-10-06",
        kind="refund",
        amount_cents=3000,
        description="Meal refund",
        original_transaction_id=dining["id"],
    )
    assert refund["category_id"] == dining["category_id"]
    session = get_session_factory()()
    try:
        october = period_totals(
            session,
            start=__import__("datetime").date(2026, 10, 1),
            end_exclusive=__import__("datetime").date(2026, 11, 1),
            category_id=_category("expense", "Dining"),
        )
        whole = period_totals(
            session,
            start=__import__("datetime").date(2026, 10, 1),
            end_exclusive=__import__("datetime").date(2026, 11, 1),
        )
    finally:
        session.close()
    assert october.net_expense_cents == 7000
    assert whole.income_cents == 0
    assert whole.refunds_cents == 3000
    balances = client.get("/api/v1/accounts").json()
    assert balances["tracked_balance_cents"] == 1_500_000 - 1_200_000 - 10000 + 3000
    assert expense["kind"] == "expense"


def test_ut04_transfer_does_not_change_income_or_expense(client: TestClient, today: None) -> None:
    del today
    first = _create_account(client, "Bank A", opening=100000)
    second = _create_account(client, "Bank B")
    created = client.post(
        "/api/v1/transfers",
        json={
            "from_account_id": first,
            "to_account_id": second,
            "transacted_on": "2026-10-10",
            "amount_cents": 50000,
            "description": "Internal transfer",
        },
    )
    assert created.status_code == 201, created.text
    accounts = {item["name"]: item for item in client.get("/api/v1/accounts").json()["accounts"]}
    assert accounts["Bank A"]["current_balance_cents"] == 50000
    assert accounts["Bank B"]["current_balance_cents"] == 50000
    from app.core.database import get_session_factory
    from datetime import date

    session = get_session_factory()()
    try:
        totals = period_totals(session, start=date(2026, 10, 1), end_exclusive=date(2026, 11, 1))
    finally:
        session.close()
    assert totals.income_cents == 0
    assert totals.gross_expense_cents == 0
    assert client.get("/api/v1/accounts").json()["tracked_balance_cents"] == 100000


def test_ut12_cannot_delete_expense_with_refund(client: TestClient, today: None) -> None:
    del today
    account_id = _create_account(client, "Cash")
    expense = _post_transaction(
        client,
        account_id=account_id,
        transacted_on="2026-10-05",
        kind="expense",
        amount_cents=-10000,
        description="Lunch",
        category_id=_category("expense", "Dining"),
    )
    _post_transaction(
        client,
        account_id=account_id,
        transacted_on="2026-10-06",
        kind="refund",
        amount_cents=3000,
        description="Refund",
        original_transaction_id=expense["id"],
    )
    rejected = client.delete(f"/api/v1/transactions/{expense['id']}")
    assert rejected.status_code == 409
    assert rejected.json()["error"]["code"] == "CONFLICT"
    assert client.get(f"/api/v1/transactions/{expense['id']}").status_code == 200


def test_ut15_failed_transfer_writes_nothing(client: TestClient, today: None, monkeypatch: pytest.MonkeyPatch) -> None:
    del today
    first = _create_account(client, "Bank A")
    second = _create_account(client, "Bank B")
    real_flush = Session.flush

    def fail_transfer_flush(self: Session, *args: object, **kwargs: object) -> None:
        pending = [item for item in self.new if getattr(item, "kind", None) == "transfer"]
        if len(pending) >= 2:
            raise IntegrityError("INSERT", {}, Exception("forced failure"))
        real_flush(self, *args, **kwargs)

    monkeypatch.setattr(Session, "flush", fail_transfer_flush)
    with pytest.raises(IntegrityError):
        client.post(
            "/api/v1/transfers",
            json={
                "from_account_id": first,
                "to_account_id": second,
                "transacted_on": "2026-10-10",
                "amount_cents": 50000,
                "description": "Should roll back",
            },
        )
    listed = client.get("/api/v1/transactions?kind=transfer")
    assert listed.status_code == 200
    assert listed.json()["total"] == 0


def test_fin02_refund_bounds_and_category_propagation(client: TestClient, today: None) -> None:
    del today
    account_id = _create_account(client, "Cash")
    expense = _post_transaction(
        client,
        account_id=account_id,
        transacted_on="2026-10-01",
        kind="expense",
        amount_cents=-10000,
        description="Lunch",
        category_id=_category("expense", "Dining"),
    )
    first = _post_transaction(
        client,
        account_id=account_id,
        transacted_on="2026-10-02",
        kind="refund",
        amount_cents=6000,
        description="Partial",
        original_transaction_id=expense["id"],
    )
    overflow = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "transacted_on": "2026-10-03",
            "kind": "refund",
            "amount_cents": 5000,
            "description": "Too much",
            "original_transaction_id": expense["id"],
        },
    )
    assert overflow.status_code == 400
    changed = client.patch(
        f"/api/v1/transactions/{expense['id']}",
        json={"category_id": _category("expense", "Groceries")},
    )
    assert changed.status_code == 200
    refund = client.get(f"/api/v1/transactions/{first['id']}")
    assert refund.json()["category_id"] == _category("expense", "Groceries")
    independent = client.patch(
        f"/api/v1/transactions/{first['id']}",
        json={"category_id": _category("expense", "Dining")},
    )
    assert independent.status_code == 400
    moved_too_late = client.patch(
        f"/api/v1/transactions/{expense['id']}",
        json={"transacted_on": "2026-10-05"},
    )
    assert moved_too_late.status_code == 400
    reduced = client.patch(
        f"/api/v1/transactions/{expense['id']}",
        json={"amount_cents": -5000},
    )
    assert reduced.status_code == 400


def test_fin03_transfer_group_is_atomic(client: TestClient, today: None) -> None:
    del today
    first = _create_account(client, "Bank A", opening=100000)
    second = _create_account(client, "Bank B")
    created = client.post(
        "/api/v1/transfers",
        json={
            "from_account_id": first,
            "to_account_id": second,
            "transacted_on": "2026-10-10",
            "amount_cents": 50000,
            "description": "Move",
        },
    )
    group_id = created.json()["transfer_group_id"]
    leg_id = created.json()["leg_ids"][0]
    rejected = client.patch(f"/api/v1/transactions/{leg_id}", json={"description": "One side"})
    assert rejected.status_code == 409
    deleted_leg = client.delete(f"/api/v1/transactions/{leg_id}")
    assert deleted_leg.status_code == 409
    updated = client.patch(
        f"/api/v1/transfers/{group_id}",
        json={"amount_cents": 20000, "description": "Smaller move"},
    )
    assert updated.status_code == 200
    accounts = {item["id"]: item["current_balance_cents"] for item in client.get("/api/v1/accounts").json()["accounts"]}
    assert accounts[first] == 80000
    assert accounts[second] == 20000
    assert client.delete(f"/api/v1/transfers/{group_id}").status_code == 204
    assert client.get(f"/api/v1/transfers/{group_id}").status_code == 404
    accounts = {item["id"]: item["current_balance_cents"] for item in client.get("/api/v1/accounts").json()["accounts"]}
    assert accounts[first] == 100000
    assert accounts[second] == 0


def test_fin04_opening_date_and_inactive_balance(client: TestClient, today: None) -> None:
    del today
    active = _create_account(client, "Active", opening=1000)
    inactive = _create_account(client, "Inactive", opening=5000)
    _post_transaction(
        client,
        account_id=active,
        transacted_on="2026-09-03",
        kind="expense",
        amount_cents=-100,
        description="Fee",
        category_id=_category("expense", "Other Expenses"),
    )
    rejected = client.patch(f"/api/v1/accounts/{active}", json={"opening_balance_date": "2026-09-03"})
    assert rejected.status_code == 400
    deactivated = client.patch(f"/api/v1/accounts/{inactive}", json={"is_active": False})
    assert deactivated.status_code == 200
    blocked = client.post(
        "/api/v1/transactions",
        json={
            "account_id": inactive,
            "transacted_on": "2026-10-01",
            "kind": "expense",
            "amount_cents": -100,
            "description": "Nope",
            "category_id": _category("expense", "Shopping"),
        },
    )
    assert blocked.status_code == 400
    listed = client.get("/api/v1/accounts").json()
    assert listed["tracked_balance_cents"] == 5900


def test_fin05_api_rejects_bad_inputs(client: TestClient, today: None) -> None:
    del today
    boolean_amount = client.post(
        "/api/v1/accounts",
        json={
            "name": "Bad",
            "type": "cash",
            "opening_balance_cents": True,
            "opening_balance_date": "2026-08-31",
        },
    )
    assert boolean_amount.status_code == 422
    assert boolean_amount.json()["error"]["code"] == "VALIDATION_ERROR"
    account_id = _create_account(client, "Cash")
    future = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "transacted_on": "2026-11-01",
            "kind": "expense",
            "amount_cents": -100,
            "description": "Future",
            "category_id": _category("expense", "Dining"),
        },
    )
    assert future.status_code == 400
    mismatched = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "transacted_on": "2026-10-01",
            "kind": "income",
            "amount_cents": 100,
            "description": "Wrong category",
            "category_id": _category("expense", "Dining"),
        },
    )
    assert mismatched.status_code == 400


def test_ledger_survives_a_new_connection(client: TestClient, today: None, database_url: str) -> None:
    del today
    account_id = _create_account(client, "Persistent", opening=4200)
    reset_engine()
    from app.main import create_app

    with TestClient(create_app()) as restarted:
        listed = restarted.get("/api/v1/accounts")
    assert listed.status_code == 200
    assert listed.json()["accounts"][0]["id"] == account_id
    assert listed.json()["tracked_balance_cents"] == 4200
    assert database_url.startswith("sqlite:///")


def test_opening_date_boundary_inactive_correction_and_account_delete(
    client: TestClient, today: None
) -> None:
    del today
    account_id = _create_account(client, "Boundary", opening=100000)
    on_opening_day = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "transacted_on": "2026-08-31",
            "kind": "expense",
            "amount_cents": -100,
            "description": "Too early",
            "category_id": _category("expense", "Dining"),
        },
    )
    assert on_opening_day.status_code == 400
    zero = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "transacted_on": "2026-09-01",
            "kind": "expense",
            "amount_cents": 0,
            "description": "Zero",
            "category_id": _category("expense", "Dining"),
        },
    )
    assert zero.status_code == 422
    expense = _post_transaction(
        client,
        account_id=account_id,
        transacted_on="2026-09-04",
        kind="expense",
        amount_cents=-2500,
        description="Cafe lunch",
        merchant="Campus Cafe",
        category_id=_category("expense", "Dining"),
    )
    deactivated = client.patch(f"/api/v1/accounts/{account_id}", json={"is_active": False})
    assert deactivated.status_code == 200
    corrected = client.patch(
        f"/api/v1/transactions/{expense['id']}",
        json={"description": "Corrected lunch"},
    )
    assert corrected.status_code == 200
    assert corrected.json()["description"] == "Corrected lunch"
    blocked_delete = client.delete(f"/api/v1/accounts/{account_id}")
    assert blocked_delete.status_code == 409
    assert client.get("/api/v1/accounts").json()["tracked_balance_cents"] == 97500

    empty_id = _create_account(client, "Empty")
    assert client.delete(f"/api/v1/accounts/{empty_id}").status_code == 204


def test_transaction_search_and_exclusive_end_date(client: TestClient, today: None) -> None:
    del today
    account_id = _create_account(client, "Searchable")
    _post_transaction(
        client,
        account_id=account_id,
        transacted_on="2026-09-01",
        kind="expense",
        amount_cents=-1000,
        description="Alpha lunch",
        category_id=_category("expense", "Dining"),
    )
    _post_transaction(
        client,
        account_id=account_id,
        transacted_on="2026-09-03",
        kind="expense",
        amount_cents=-2000,
        description="Beta groceries",
        category_id=_category("expense", "Groceries"),
    )
    found = client.get("/api/v1/transactions?q=alpha")
    assert found.status_code == 200
    assert found.json()["total"] == 1
    assert found.json()["items"][0]["description"] == "Alpha lunch"
    window = client.get("/api/v1/transactions?start_date=2026-09-01&end_date=2026-09-03")
    assert window.json()["total"] == 1
    assert window.json()["items"][0]["transacted_on"] == "2026-09-01"
    forged_user = client.post(
        "/api/v1/accounts",
        json={
            "name": "Forged",
            "type": "cash",
            "opening_balance_cents": 0,
            "opening_balance_date": "2026-08-31",
            "user_id": "someone-else",
        },
    )
    assert forged_user.status_code == 422


def test_refund_can_be_deleted_before_its_expense(client: TestClient, today: None) -> None:
    del today
    account_id = _create_account(client, "Refundable")
    expense = _post_transaction(
        client,
        account_id=account_id,
        transacted_on="2026-10-01",
        kind="expense",
        amount_cents=-8000,
        description="Ticket",
        category_id=_category("expense", "Transportation"),
    )
    refund = _post_transaction(
        client,
        account_id=account_id,
        transacted_on="2026-10-02",
        kind="refund",
        amount_cents=8000,
        description="Ticket refund",
        original_transaction_id=expense["id"],
    )
    same_account = client.post(
        "/api/v1/transfers",
        json={
            "from_account_id": account_id,
            "to_account_id": account_id,
            "transacted_on": "2026-10-03",
            "amount_cents": 100,
            "description": "Same account",
        },
    )
    assert same_account.status_code == 400
    assert client.delete(f"/api/v1/transactions/{refund['id']}").status_code == 204
    assert client.delete(f"/api/v1/transactions/{expense['id']}").status_code == 204


def test_opening_balance_change_recalculates_current_balance(client: TestClient, today: None) -> None:
    del today
    account_id = _create_account(client, "Adjustable", opening=100000)
    _post_transaction(
        client,
        account_id=account_id,
        transacted_on="2026-09-02",
        kind="expense",
        amount_cents=-10000,
        description="Books",
        category_id=_category("expense", "Education"),
    )
    updated = client.patch(
        f"/api/v1/accounts/{account_id}",
        json={"opening_balance_cents": 250000},
    )
    assert updated.status_code == 200
    assert updated.json()["current_balance_cents"] == 240000
    assert updated.json()["balance_as_of"] == "2026-10-31"


def test_custom_category_is_unique_per_direction(client: TestClient, today: None) -> None:
    del today
    created = client.post("/api/v1/categories", json={"name": "Part-time", "direction": "income"})
    assert created.status_code == 201, created.text
    assert created.json()["is_system"] is False
    duplicate = client.post("/api/v1/categories", json={"name": "Part-time", "direction": "income"})
    assert duplicate.status_code == 409
    other_direction = client.post("/api/v1/categories", json={"name": "Part-time", "direction": "expense"})
    assert other_direction.status_code == 201


def test_settings_hides_model_secret(client: TestClient, today: None) -> None:
    del today
    response = client.get("/api/v1/settings")
    assert response.status_code == 200
    body = response.json()
    assert body["currency"] == "HKD"
    assert body["timezone"] == "Asia/Hong_Kong"
    assert body["model_configured"] is False
    assert "api_key" not in response.text
