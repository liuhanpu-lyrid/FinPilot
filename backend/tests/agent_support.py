from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.clock import FixedClock, set_clock
from app.core.database import get_session_factory
from app.models.analytics import AccountMonthCoverage, Budget
from app.models.ledger import Transaction
from app.models.planning import GoalAllocation, SavingsGoal
from app.services.seed import category_key


@pytest.fixture
def today(database_url: str) -> None:
    del database_url
    set_clock(FixedClock(datetime(2026, 12, 2, 4, 0, tzinfo=timezone.utc)))


def category_id(direction: str, name: str) -> str:
    return category_key(direction, name)


def counts() -> dict[str, int]:
    session = get_session_factory()()
    try:
        return {
            "transactions": int(session.scalar(select(func.count()).select_from(Transaction)) or 0),
            "budgets": int(session.scalar(select(func.count()).select_from(Budget)) or 0),
            "goals": int(session.scalar(select(func.count()).select_from(SavingsGoal)) or 0),
            "allocations": int(session.scalar(select(func.count()).select_from(GoalAllocation)) or 0),
            "coverage": int(session.scalar(select(func.count()).select_from(AccountMonthCoverage)) or 0),
        }
    finally:
        session.rollback()
        session.close()


def _post(client: TestClient, path: str, payload: dict[str, object]) -> dict[str, object]:
    response = client.post(path, json=payload)
    assert response.status_code in {200, 201}, response.text
    body = response.json()
    assert isinstance(body, dict)
    return body


def create_account(client: TestClient, name: str) -> str:
    body = _post(
        client,
        "/api/v1/accounts",
        {
            "name": name,
            "type": "bank" if name == "Bank" else "cash",
            "opening_balance_cents": 0,
            "opening_balance_date": "2026-07-31",
        },
    )
    return str(body["id"])


def post_transaction(client: TestClient, **payload: object) -> str:
    body = _post(client, "/api/v1/transactions", payload)
    return str(body["id"])


def confirm(client: TestClient, account_id: str, month: str) -> None:
    response = client.put(f"/api/v1/coverage/{account_id}/{month}", json={"status": "confirmed"})
    assert response.status_code == 200, response.text


def seed_rich_ledger(client: TestClient) -> dict[str, str]:
    bank = create_account(client, "Bank")
    cash = create_account(client, "Cash")
    dining = category_id("expense", "Dining")
    groceries = category_id("expense", "Groceries")
    entertainment = category_id("expense", "Entertainment")
    salary = category_id("income", "Salary")
    post_transaction(
        client,
        account_id=bank,
        transacted_on="2026-09-01",
        kind="income",
        amount_cents=1_000_000,
        description="September salary",
        category_id=salary,
    )
    post_transaction(
        client,
        account_id=bank,
        transacted_on="2026-09-02",
        kind="expense",
        amount_cents=-200_000,
        description="September dining",
        merchant="Cafe",
        category_id=dining,
    )
    post_transaction(
        client,
        account_id=bank,
        transacted_on="2026-10-01",
        kind="income",
        amount_cents=1_000_000,
        description="October salary",
        category_id=salary,
    )
    october_dining = post_transaction(
        client,
        account_id=bank,
        transacted_on="2026-10-05",
        kind="expense",
        amount_cents=-100_000,
        description="October dining",
        merchant="Cafe",
        category_id=dining,
    )
    post_transaction(
        client,
        account_id=bank,
        transacted_on="2026-10-15",
        kind="expense",
        amount_cents=-50_000,
        description="October groceries",
        merchant="Wellcome",
        category_id=groceries,
    )
    post_transaction(
        client,
        account_id=bank,
        transacted_on="2026-11-01",
        kind="income",
        amount_cents=1_500_000,
        description="November salary",
        category_id=salary,
    )
    post_transaction(
        client,
        account_id=bank,
        transacted_on="2026-11-03",
        kind="expense",
        amount_cents=-180_000,
        description="November dining",
        merchant="Campus Cafe",
        category_id=dining,
    )
    post_transaction(
        client,
        account_id=bank,
        transacted_on="2026-11-10",
        kind="refund",
        amount_cents=100_000,
        description="October dining refund",
        merchant="Campus Cafe",
        original_transaction_id=october_dining,
    )
    post_transaction(
        client,
        account_id=bank,
        transacted_on="2026-11-12",
        kind="expense",
        amount_cents=-40_000,
        description="November show",
        merchant="Netflix",
        category_id=entertainment,
    )
    post_transaction(
        client,
        account_id=bank,
        transacted_on="2026-12-01",
        kind="expense",
        amount_cents=-20_000,
        description="December dining",
        merchant="Cafe",
        category_id=dining,
    )
    transfer = client.post(
        "/api/v1/transfers",
        json={
            "from_account_id": bank,
            "to_account_id": cash,
            "transacted_on": "2026-11-20",
            "amount_cents": 50_000,
            "description": "Move cash",
        },
    )
    assert transfer.status_code == 201, transfer.text
    for account_id in (bank, cash):
        for month in ("2026-09", "2026-10", "2026-11"):
            confirm(client, account_id, month)
    dining_budget = client.put(f"/api/v1/budgets/2026-11/{dining}", json={"limit_cents": 200_000})
    entertainment_budget = client.put(
        f"/api/v1/budgets/2026-11/{entertainment}",
        json={"limit_cents": 30_000},
    )
    assert dining_budget.status_code == 200, dining_budget.text
    assert entertainment_budget.status_code == 200, entertainment_budget.text
    emergency = _post(
        client,
        "/api/v1/goals",
        {"name": "Emergency fund", "target_cents": 2_000_000, "duration_months": 6},
    )
    trip = _post(
        client,
        "/api/v1/goals",
        {"name": "Trip", "target_cents": 5_000_000, "duration_months": 6},
    )
    return {
        "bank": bank,
        "cash": cash,
        "dining": dining,
        "groceries": groceries,
        "entertainment": entertainment,
        "salary": salary,
        "october_dining": october_dining,
        "emergency": str(emergency["id"]),
        "trip": str(trip["id"]),
    }
