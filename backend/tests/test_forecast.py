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


def _account(client: TestClient, name: str, opening_cents: int = 0, opening_date: str = "2026-07-31") -> str:
    response = client.post(
        "/api/v1/accounts",
        json={
            "name": name,
            "type": "bank",
            "opening_balance_cents": opening_cents,
            "opening_balance_date": opening_date,
        },
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _confirm(client: TestClient, account_id: str, month: str) -> None:
    response = client.put(f"/api/v1/coverage/{account_id}/{month}", json={"status": "confirmed"})
    assert response.status_code == 200, response.text


def _income(client: TestClient, account_id: str, day: str, cents: int) -> str:
    response = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "transacted_on": day,
            "kind": "income",
            "amount_cents": cents,
            "description": "Pay",
            "category_id": SALARY,
        },
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _expense(client: TestClient, account_id: str, day: str, cents: int) -> str:
    response = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "transacted_on": day,
            "kind": "expense",
            "amount_cents": -abs(cents),
            "description": "Meal",
            "category_id": DINING,
        },
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _basis(report: dict[str, object]) -> dict[str, dict[str, object]]:
    months = report["basis_months"]
    assert isinstance(months, list)
    return {str(item["month"]): item for item in months}


def test_zero_one_and_two_eligible_months_do_not_reach_outside_the_window(client: TestClient, today: None) -> None:
    del today
    account_id = _account(client, "Window Bank")
    _income(client, account_id, "2026-08-15", 999_999)
    _confirm(client, account_id, "2026-08")
    empty = client.get("/api/v1/forecasts/cashflow")
    assert empty.status_code == 200, empty.text
    none = empty.json()
    assert none["status"] == "insufficient_data"
    assert none["sample_size"] == 0
    assert none["confidence"] is None
    assert none["mean_surplus_cents"] is None
    assert none["months"] is None
    assert none["method"] == "historical_mean_v1"
    assert none["window_months"] == ["2026-09", "2026-10", "2026-11"]
    assert none["opening_balance_cents"] == 999_999
    assert [item["reason"] for item in none["missing_months"]] == ["unconfirmed", "unconfirmed", "unconfirmed"]
    assert "2026-08" not in none["window_months"]

    _income(client, account_id, "2026-11-04", 200_000)
    _confirm(client, account_id, "2026-11")
    one = client.get("/api/v1/forecasts/cashflow?horizon_months=1").json()
    assert one["status"] == "ok"
    assert one["confidence"] == "low"
    assert one["sample_size"] == 1
    assert one["mean_surplus_cents"] == 200_000
    assert list(_basis(one)) == ["2026-11"]
    assert one["forecast_start_month"] == "2027-01"
    assert one["opening_balance_cents"] == 1_199_999
    assert one["months"] == [
        {"month": "2027-01", "expected_surplus_cents": 200_000, "projected_balance_cents": 1_399_999}
    ]
    assert "low_confidence" in one["warnings"]

    _income(client, account_id, "2026-09-04", 111)
    _income(client, account_id, "2026-10-04", 300_000)
    _confirm(client, account_id, "2026-10")
    two = client.get("/api/v1/forecasts/cashflow?horizon_months=1").json()
    assert two["sample_size"] == 2
    assert two["confidence"] == "low"
    assert two["mean_surplus_cents"] == 250_000
    assert list(_basis(two)) == ["2026-10", "2026-11"]
    assert two["missing_months"] == [{"month": "2026-09", "reason": "unconfirmed"}]
    assert "2026-08" not in [item["month"] for item in two["basis_months"]]


def test_fct01_three_month_mean_starts_next_month_and_accumulates(client: TestClient, today: None) -> None:
    del today
    account_id = _account(client, "Forecast Bank")
    _income(client, account_id, "2026-09-02", 200_000)
    _income(client, account_id, "2026-10-02", 300_000)
    _income(client, account_id, "2026-11-02", 400_000)
    for month in ("2026-09", "2026-10", "2026-11"):
        _confirm(client, account_id, month)
    report = client.get("/api/v1/forecasts/cashflow?horizon_months=12")
    assert report.status_code == 200, report.text
    body = report.json()
    assert body["mean_surplus_cents"] == 300_000
    assert body["confidence"] == "medium"
    assert body["sample_size"] == 3
    assert body["forecast_start_month"] == "2027-01"
    assert body["opening_balance_cents"] == 900_000
    assert body["months"][0] == {
        "month": "2027-01",
        "expected_surplus_cents": 300_000,
        "projected_balance_cents": 1_200_000,
    }
    assert body["months"][11] == {
        "month": "2027-12",
        "expected_surplus_cents": 300_000,
        "projected_balance_cents": 4_500_000,
    }
    assert len(body["months"]) == 12
    assert "Cash flow from the as-of date until the first forecast month is assumed to be zero." in body["assumptions"]
    rejected = client.get("/api/v1/forecasts/cashflow?horizon_months=0")
    assert rejected.status_code == 422
    assert client.get("/api/v1/forecasts/cashflow?horizon_months=13").status_code == 422


def test_confirmed_zero_month_cross_month_refund_and_negative_capacity(client: TestClient, today: None) -> None:
    del today
    account_id = _account(client, "Signed Bank")
    expense_id = _expense(client, account_id, "2026-09-15", 100_000)
    refund = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "transacted_on": "2026-10-02",
            "kind": "refund",
            "amount_cents": 100_000,
            "description": "Meal refund",
            "original_transaction_id": expense_id,
        },
    )
    assert refund.status_code == 201, refund.text
    for month in ("2026-09", "2026-10", "2026-11"):
        _confirm(client, account_id, month)
    report = client.get("/api/v1/forecasts/cashflow?horizon_months=1").json()
    basis = _basis(report)
    assert basis["2026-09"]["surplus_cents"] == -100_000
    assert basis["2026-09"]["net_expense_cents"] == 100_000
    assert basis["2026-10"]["surplus_cents"] == 100_000
    assert basis["2026-10"]["net_expense_cents"] == -100_000
    assert basis["2026-11"]["surplus_cents"] == 0
    assert basis["2026-11"]["confirmed_zero_activity"] is True
    assert report["mean_surplus_cents"] == 0
    assert "confirmed_zero_activity_included" in report["warnings"]


def test_negative_savings_capacity_projects_a_falling_balance(client: TestClient, today: None) -> None:
    del today
    account_id = _account(client, "Deficit Bank")
    for day, month in (("2026-09-08", "2026-09"), ("2026-10-08", "2026-10"), ("2026-11-08", "2026-11")):
        _expense(client, account_id, day, 50_000)
        _confirm(client, account_id, month)
    deficit = client.get("/api/v1/forecasts/cashflow?horizon_months=2").json()
    assert deficit["mean_surplus_cents"] == -50_000
    assert deficit["status"] == "ok"
    assert deficit["opening_balance_cents"] == -150_000
    assert deficit["months"][0]["projected_balance_cents"] == -200_000
    assert deficit["months"][1]["projected_balance_cents"] == -250_000
    assert "negative_savings_capacity" in deficit["warnings"]
    portfolio = client.get("/api/v1/goals").json()["portfolio"]
    assert portfolio["total_allocated_cents"] == 0
    assert portfolio["tracked_balance_cents"] == -150_000
    assert portfolio["allocation_exceeds_balance"] is False


def test_mid_month_opening_is_excluded_without_changing_coverage_qualification(client: TestClient, today: None) -> None:
    del today
    full = _account(client, "Full Bank")
    partial = _account(client, "Partial Bank", opening_date="2026-10-15")
    _income(client, full, "2026-09-06", 100)
    _income(client, full, "2026-10-06", 999_999)
    _income(client, full, "2026-11-06", 300)
    for month in ("2026-09", "2026-10", "2026-11"):
        _confirm(client, full, month)
    _confirm(client, partial, "2026-11")
    coverage = client.get("/api/v1/coverage?month=2026-10").json()
    assert coverage["qualified"] is True
    report = client.get("/api/v1/forecasts/cashflow?horizon_months=1").json()
    assert report["sample_size"] == 2
    assert report["confidence"] == "low"
    assert report["mean_surplus_cents"] == 200
    assert list(_basis(report)) == ["2026-09", "2026-11"]
    assert {"month": "2026-10", "reason": "mid_month_opening"} in report["missing_months"]
    assert "mid_month_opening_excluded" in report["warnings"]


def test_current_month_cash_flow_is_in_the_opening_balance_only(client: TestClient, today: None) -> None:
    del today
    account_id = _account(client, "Current Bank")
    for day, month in (("2026-09-09", "2026-09"), ("2026-10-09", "2026-10"), ("2026-11-09", "2026-11")):
        _income(client, account_id, day, 100_000)
        _confirm(client, account_id, month)
    _income(client, account_id, "2026-12-01", 500_000)
    report = client.get("/api/v1/forecasts/cashflow?horizon_months=2").json()
    assert report["mean_surplus_cents"] == 100_000
    assert "2026-12" not in _basis(report)
    assert report["opening_balance_cents"] == 800_000
    assert report["months"][0]["projected_balance_cents"] == 900_000
    assert report["months"][1]["projected_balance_cents"] == 1_000_000
    assert "partial_current_month_assumed_zero" in report["warnings"]


def test_inactive_account_remains_in_the_opening_balance(client: TestClient, today: None) -> None:
    del today
    account_id = _account(client, "Inactive Bank", opening_cents=250_000)
    for month in ("2026-09", "2026-10", "2026-11"):
        _confirm(client, account_id, month)
    updated = client.patch(f"/api/v1/accounts/{account_id}", json={"is_active": False})
    assert updated.status_code == 200, updated.text
    report = client.get("/api/v1/forecasts/cashflow?horizon_months=1").json()
    assert report["sample_size"] == 3
    assert report["mean_surplus_cents"] == 0
    assert report["opening_balance_cents"] == 250_000
    assert report["months"][0]["projected_balance_cents"] == 250_000


def test_cov02_editing_a_confirmed_month_removes_it_from_the_forecast(client: TestClient, today: None) -> None:
    del today
    account_id = _account(client, "Editable Forecast")
    september = _income(client, account_id, "2026-09-11", 200_000)
    _income(client, account_id, "2026-10-11", 300_000)
    _income(client, account_id, "2026-11-11", 400_000)
    for month in ("2026-09", "2026-10", "2026-11"):
        _confirm(client, account_id, month)
    before = client.get("/api/v1/forecasts/cashflow").json()
    assert before["sample_size"] == 3
    assert before["mean_surplus_cents"] == 300_000
    edited = client.patch(f"/api/v1/transactions/{september}", json={"description": "Pay revised"})
    assert edited.status_code == 200, edited.text
    after = client.get("/api/v1/forecasts/cashflow").json()
    assert after["sample_size"] == 2
    assert after["confidence"] == "low"
    assert after["mean_surplus_cents"] == 350_000
    assert after["window_months"] == ["2026-09", "2026-10", "2026-11"]
    assert after["missing_months"] == [{"month": "2026-09", "reason": "unconfirmed"}]
    assert list(_basis(after)) == ["2026-10", "2026-11"]
