from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.core.clock import FixedClock, set_clock
from app.services.seed import category_key

DINING = category_key("expense", "Dining")
SALARY = category_key("income", "Salary")


@pytest.fixture
def today(database_url: str) -> None:
    del database_url
    set_clock(FixedClock(datetime(2026, 12, 1, 2, 0, tzinfo=timezone.utc)))


def _account(client: TestClient) -> str:
    response = client.post(
        "/api/v1/accounts",
        json={
            "name": "Simulator Bank",
            "type": "bank",
            "opening_balance_cents": 0,
            "opening_balance_date": "2026-07-31",
        },
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _confirm_window(client: TestClient, account_id: str) -> None:
    for month in ("2026-09", "2026-10", "2026-11"):
        response = client.put(f"/api/v1/coverage/{account_id}/{month}", json={"status": "confirmed"})
        assert response.status_code == 200, response.text


def _post(client: TestClient, **payload: object) -> str:
    response = client.post("/api/v1/transactions", json=payload)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _seed_surplus(client: TestClient, account_id: str) -> None:
    for day in ("2026-09-04", "2026-10-04", "2026-11-04"):
        _post(
            client,
            account_id=account_id,
            transacted_on=day,
            kind="income",
            amount_cents=340_000,
            description="Pay",
            category_id=SALARY,
        )
        _post(
            client,
            account_id=account_id,
            transacted_on=day,
            kind="expense",
            amount_cents=-40_000,
            description="Meal",
            category_id=DINING,
        )
    _confirm_window(client, account_id)


def _simulate(client: TestClient, **payload: object) -> object:
    body: dict[str, object] = {
        "target_cents": 2_000_000,
        "already_allocated_cents": 0,
        "duration_months": 6,
        "monthly_income_adjustment_cents": 0,
        "monthly_expense_reductions_cents": {},
    }
    body.update(payload)
    return client.post("/api/v1/goals/simulate", json=body)


def _persistent_counts(client: TestClient) -> tuple[int, int, str]:
    goals = client.get("/api/v1/goals").json()["goals"]
    transactions = client.get("/api/v1/transactions?page_size=1").json()["total"]
    coverage = client.get("/api/v1/coverage?month=2026-09").json()["applicable"][0]["status"]
    return len(goals), int(transactions), str(coverage)


def test_ut07_gap_closes_when_the_category_reduction_is_within_the_baseline(client: TestClient, today: None) -> None:
    del today
    account_id = _account(client)
    _seed_surplus(client, account_id)
    before = _persistent_counts(client)
    baseline = _simulate(client)
    assert baseline.status_code == 200, baseline.text
    body = baseline.json()
    assert body["required_per_month_cents"] == 333_334
    assert body["historical_capacity_cents"] == 300_000
    assert body["adjusted_capacity_cents"] == 300_000
    assert body["monthly_gap_cents"] == 33_334
    assert body["feasible"] is False
    assert body["projected_additional_savings_cents"] == 1_800_000
    assert body["estimated_total_savings_cents"] == 1_800_000
    assert body["sample_size"] == 3
    assert body["confidence"] == "medium"
    assert body["data_period"] == {"start_month": "2026-09", "end_month": "2026-11"}
    dining = next(item for item in body["category_baselines"] if item["category_id"] == DINING)
    assert dining["mean_net_expense_cents"] == 40_000
    assert dining["reduction_cap_cents"] == 40_000
    adjusted = _simulate(client, monthly_expense_reductions_cents={DINING: 40_000})
    assert adjusted.status_code == 200, adjusted.text
    saved = adjusted.json()
    assert saved["adjusted_capacity_cents"] == 340_000
    assert saved["monthly_gap_cents"] == 0
    assert saved["feasible"] is True
    assert saved["estimated_total_savings_cents"] == 2_040_000
    assert saved["monthly_expense_reductions_cents"] == {DINING: 40_000}
    assert _persistent_counts(client) == before


def test_goal03_rejects_excessive_reductions_and_leaves_records_unchanged(client: TestClient, today: None) -> None:
    del today
    account_id = _account(client)
    _seed_surplus(client, account_id)
    created = client.post("/api/v1/goals", json={"name": "Untouched", "target_cents": 80_000, "duration_months": 4})
    assert created.status_code == 201, created.text
    before = _persistent_counts(client)
    goal_before = client.get(f"/api/v1/goals/{created.json()['id']}").json()
    excessive = _simulate(client, monthly_expense_reductions_cents={DINING: 40_001})
    assert excessive.status_code == 400
    assert excessive.json()["error"]["details"] == {
        "category_id": DINING,
        "reduction_cents": 40_001,
        "baseline_cents": 40_000,
    }
    income = _simulate(client, monthly_income_adjustment_cents=-340_001)
    assert income.status_code == 400
    assert income.json()["error"]["details"] == {"adjustment_cents": -340_001, "mean_income_cents": 340_000}
    named = _simulate(client, monthly_expense_reductions_cents={"Dining": 100})
    assert named.status_code == 404
    salary = _simulate(client, monthly_expense_reductions_cents={SALARY: 100})
    assert salary.status_code == 400
    assert _persistent_counts(client) == before
    assert client.get(f"/api/v1/goals/{created.json()['id']}").json() == goal_before
    allowed_decrease = _simulate(client, monthly_income_adjustment_cents=-340_000)
    assert allowed_decrease.status_code == 200, allowed_decrease.text
    decreased = allowed_decrease.json()
    assert decreased["adjusted_capacity_cents"] == -40_000
    assert decreased["feasible"] is False
    assert decreased["monthly_gap_cents"] == 333_334
    assert "negative_savings_capacity" in decreased["warnings"]
    assert _persistent_counts(client) == before


def test_ut09_missing_history_returns_null_feasibility_unless_the_target_is_already_met(
    client: TestClient, today: None
) -> None:
    del today
    _account(client)
    missing = _simulate(client)
    assert missing.status_code == 200, missing.text
    body = missing.json()
    assert body["status"] == "insufficient_data"
    assert body["sample_size"] == 0
    assert body["required_per_month_cents"] == 333_334
    assert body["historical_capacity_cents"] is None
    assert body["adjusted_capacity_cents"] is None
    assert body["monthly_gap_cents"] is None
    assert body["feasible"] is None
    assert body["estimated_total_savings_cents"] is None
    assert body["target_met"] is False
    blocked = _simulate(client, monthly_income_adjustment_cents=1)
    assert blocked.status_code == 400
    met = _simulate(client, already_allocated_cents=2_000_000)
    assert met.status_code == 200, met.text
    achieved = met.json()
    assert achieved["target_met"] is True
    assert achieved["required_per_month_cents"] == 0
    assert achieved["monthly_gap_cents"] == 0
    assert achieved["feasible"] is True
    assert achieved["historical_capacity_cents"] is None
    assert achieved["projected_additional_savings_cents"] is None
    assert achieved["estimated_total_savings_cents"] == 2_000_000
    assert any("already covered" in item for item in achieved["assumptions"])


def test_category_reduction_cap_uses_signed_net_expense(client: TestClient, today: None) -> None:
    del today
    account_id = _account(client)
    for day in ("2026-09-05", "2026-10-05"):
        _post(
            client,
            account_id=account_id,
            transacted_on=day,
            kind="expense",
            amount_cents=-40_000,
            description="Meal",
            category_id=DINING,
        )
    november = _post(
        client,
        account_id=account_id,
        transacted_on="2026-11-05",
        kind="expense",
        amount_cents=-40_000,
        description="Meal",
        category_id=DINING,
    )
    refund = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "transacted_on": "2026-11-06",
            "kind": "refund",
            "amount_cents": 10_000,
            "description": "Meal refund",
            "original_transaction_id": november,
        },
    )
    assert refund.status_code == 201, refund.text
    _confirm_window(client, account_id)
    within = _simulate(client, target_cents=100_000, duration_months=1, monthly_expense_reductions_cents={DINING: 36_667})
    assert within.status_code == 200, within.text
    assert within.json()["adjusted_capacity_cents"] == 0
    over = _simulate(client, target_cents=100_000, duration_months=1, monthly_expense_reductions_cents={DINING: 36_668})
    assert over.status_code == 400
    assert over.json()["error"]["details"]["baseline_cents"] == 36_667
