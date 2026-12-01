from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.core.clock import FixedClock, set_clock
from app.services.seed import category_key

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


def _goal(client: TestClient, **payload: object) -> dict[str, object]:
    body = {"name": "Emergency fund", "target_cents": 2_000_000, "duration_months": 6}
    body.update(payload)
    response = client.post("/api/v1/goals", json=body)
    assert response.status_code == 201, response.text
    parsed = response.json()
    assert isinstance(parsed, dict)
    return parsed


def _snapshot(client: TestClient) -> tuple[int, int]:
    accounts = client.get("/api/v1/accounts").json()
    transactions = client.get("/api/v1/transactions?page_size=1").json()
    return int(accounts["tracked_balance_cents"]), int(transactions["total"])


def test_goal01_required_savings_uses_dynamic_remaining_months(client: TestClient, today: None) -> None:
    del today
    created = _goal(client)
    assert created["created_on"] == "2026-12-01"
    assert created["deadline_on"] == "2027-06-01"
    assert created["duration_months"] == 6
    assert created["remaining_months"] == 6
    assert created["state"] == "active"
    assert created["required_per_month_cents"] == 333_334
    assert created["allocated_cents"] == 0
    assert created["remaining_cents"] == 2_000_000
    assert created["completion_percent"] == "0.00"
    assert created["allocations"] == [
        {
            "id": None,
            "source": "initial",
            "allocated_on": "2026-12-01",
            "delta_cents": 0,
            "note": None,
            "created_at": created["allocations"][0]["created_at"],
        }
    ]
    shortened = client.patch(f"/api/v1/goals/{created['id']}", json={"deadline_on": "2027-01-15"})
    assert shortened.status_code == 200, shortened.text
    body = shortened.json()
    assert body["duration_months"] == 6
    assert body["deadline_on"] == "2027-01-15"
    assert body["remaining_months"] == 2
    assert body["required_per_month_cents"] == 1_000_000


def test_goal_schedule_accepts_a_deadline_and_rejects_a_mismatch(client: TestClient, today: None) -> None:
    del today
    explicit = _goal(client, duration_months=None, deadline_on="2027-06-01")
    assert explicit["duration_months"] == 6
    assert explicit["deadline_on"] == "2027-06-01"
    matched = _goal(client, name="Matched", duration_months=6, deadline_on="2027-06-01")
    assert matched["deadline_on"] == "2027-06-01"
    mismatched = client.post(
        "/api/v1/goals",
        json={"name": "Mismatch", "target_cents": 100, "duration_months": 6, "deadline_on": "2027-05-01"},
    )
    assert mismatched.status_code == 400
    distant = client.post(
        "/api/v1/goals",
        json={"name": "Distant", "target_cents": 100, "deadline_on": "2030-01-01"},
    )
    assert distant.status_code == 400
    blank = client.post("/api/v1/goals", json={"name": "  ", "target_cents": 100, "duration_months": 1})
    assert blank.status_code == 400
    rejected = client.post(
        "/api/v1/goals",
        json={"name": "Owned", "target_cents": 100, "duration_months": 1, "user_id": "other-user"},
    )
    assert rejected.status_code == 422
    boolean_amount = client.post("/api/v1/goals", json={"name": "Bool", "target_cents": True, "duration_months": 1})
    assert boolean_amount.status_code == 422


def test_month_end_creation_and_deadline_day_become_overdue(client: TestClient, database_url: str) -> None:
    del database_url
    set_clock(FixedClock(datetime(2026, 1, 31, 2, 0, tzinfo=timezone.utc)))
    created = _goal(client, name="Month end", target_cents=100_000, duration_months=1)
    assert created["created_on"] == "2026-01-31"
    assert created["deadline_on"] == "2026-02-28"
    assert created["remaining_months"] == 1
    assert created["required_per_month_cents"] == 100_000
    set_clock(FixedClock(datetime(2026, 2, 28, 2, 0, tzinfo=timezone.utc)))
    overdue = client.get(f"/api/v1/goals/{created['id']}")
    assert overdue.status_code == 200, overdue.text
    body = overdue.json()
    assert body["state"] == "overdue"
    assert body["overdue"] is True
    assert body["remaining_months"] == 0
    assert body["required_per_month_cents"] is None
    assert body["stored_status"] == "active"
    listed = client.get("/api/v1/goals").json()
    assert listed["portfolio"]["overdue_goal_ids"] == [created["id"]]
    assert listed["portfolio"]["active_required_per_month_cents"] == 0
    assert "overdue_goals_excluded" in listed["portfolio"]["warnings"]


def test_goal02_allocations_do_not_change_the_ledger_and_can_reopen_a_goal(client: TestClient, today: None) -> None:
    del today
    account_id = _account(client, "Reserve Bank", opening_cents=50_000)
    before = _snapshot(client)
    created = _goal(client, target_cents=10_000, initial_allocated_cents=15_000, duration_months=6)
    assert created["state"] == "completed"
    assert created["stored_status"] == "completed"
    assert created["allocated_cents"] == 15_000
    assert created["remaining_cents"] == 0
    assert created["required_per_month_cents"] == 0
    assert created["completion_percent"] == "150.00"
    assert _snapshot(client) == before
    increased = client.post(
        f"/api/v1/goals/{created['id']}/allocations",
        json={"delta_cents": 5_000, "allocated_on": "2026-12-01", "note": " Extra "},
    )
    assert increased.status_code == 200, increased.text
    assert increased.json()["allocation"]["delta_cents"] == 5_000
    assert increased.json()["allocation"]["note"] == "Extra"
    assert increased.json()["goal"]["allocated_cents"] == 20_000
    reopened = client.post(
        f"/api/v1/goals/{created['id']}/allocations",
        json={"delta_cents": -12_000, "allocated_on": "2026-12-01"},
    )
    assert reopened.status_code == 200, reopened.text
    goal = reopened.json()["goal"]
    assert goal["state"] == "active"
    assert goal["stored_status"] == "active"
    assert goal["allocated_cents"] == 8_000
    assert goal["remaining_cents"] == 2_000
    assert goal["required_per_month_cents"] == 334
    assert goal["completion_percent"] == "80.00"
    history = [item["source"] for item in goal["allocations"]]
    assert history == ["initial", "adjustment", "adjustment"]
    negative = client.post(
        f"/api/v1/goals/{created['id']}/allocations",
        json={"delta_cents": -9_000, "allocated_on": "2026-12-01"},
    )
    assert negative.status_code == 400
    assert negative.json()["error"]["details"]["allocated_cents"] == -1_000
    future = client.post(
        f"/api/v1/goals/{created['id']}/allocations",
        json={"delta_cents": 100, "allocated_on": "2026-12-02"},
    )
    assert future.status_code == 400
    early = client.post(
        f"/api/v1/goals/{created['id']}/allocations",
        json={"delta_cents": 100, "allocated_on": "2026-11-30"},
    )
    assert early.status_code == 400
    assert _snapshot(client) == before
    detail = client.get(f"/api/v1/goals/{created['id']}").json()
    assert detail["allocated_cents"] == 8_000
    assert client.get("/api/v1/transactions?page_size=1").json()["total"] == 0
    del account_id


def test_archive_hides_a_goal_until_it_is_reactivated(client: TestClient, today: None) -> None:
    del today
    created = _goal(client, name="Trip", target_cents=50_000, duration_months=4)
    mixed = client.patch(f"/api/v1/goals/{created['id']}", json={"status": "archived", "name": "New name"})
    assert mixed.status_code == 400
    archived = client.patch(f"/api/v1/goals/{created['id']}", json={"status": "archived"})
    assert archived.status_code == 200, archived.text
    assert archived.json()["state"] == "archived"
    assert archived.json()["required_per_month_cents"] is None
    hidden = client.get("/api/v1/goals").json()
    assert hidden["goals"] == []
    assert hidden["portfolio"]["total_allocated_cents"] == 0
    visible = client.get("/api/v1/goals?include_archived=true").json()
    assert [item["id"] for item in visible["goals"]] == [created["id"]]
    blocked = client.post(
        f"/api/v1/goals/{created['id']}/allocations",
        json={"delta_cents": 100, "allocated_on": "2026-12-01"},
    )
    assert blocked.status_code == 400
    renamed = client.patch(f"/api/v1/goals/{created['id']}", json={"name": "Still archived"})
    assert renamed.status_code == 400
    restored = client.patch(f"/api/v1/goals/{created['id']}", json={"status": "active", "name": "Trip restored"})
    assert restored.status_code == 200, restored.text
    assert restored.json()["state"] == "active"
    assert restored.json()["name"] == "Trip restored"
    missing = client.get("/api/v1/goals/missing-goal")
    assert missing.status_code == 404
    assert client.delete(f"/api/v1/goals/{created['id']}").status_code == 405


def test_multiple_goals_share_one_capacity_and_allocations_can_exceed_balance(client: TestClient, today: None) -> None:
    del today
    account_id = _account(client, "Capacity Bank")
    for month, day in (("2026-09", "2026-09-03"), ("2026-10", "2026-10-03"), ("2026-11", "2026-11-03")):
        _income(client, account_id, day, 300_000)
        _confirm(client, account_id, month)
    first = _goal(client, name="Books", target_cents=1_200_000, duration_months=6)
    second = _goal(client, name="Travel", target_cents=1_200_000, duration_months=6)
    listed = client.get("/api/v1/goals").json()
    by_name = {item["name"]: item for item in listed["goals"]}
    assert by_name["Books"]["required_per_month_cents"] == 200_000
    assert by_name["Books"]["feasible_alone"] is True
    assert by_name["Travel"]["feasible_alone"] is True
    portfolio = listed["portfolio"]
    assert portfolio["shared_capacity_cents"] == 300_000
    assert portfolio["active_required_per_month_cents"] == 400_000
    assert portfolio["aggregate_gap_cents"] == 100_000
    assert portfolio["jointly_feasible"] is False
    assert portfolio["sample_size"] == 3
    assert "goals_compete_for_capacity" in portfolio["warnings"]
    assert portfolio["tracked_balance_cents"] == 900_000
    assert portfolio["allocation_exceeds_balance"] is False
    reserved = client.post(
        f"/api/v1/goals/{first['id']}/allocations",
        json={"delta_cents": 1_000_000, "allocated_on": "2026-12-01"},
    )
    assert reserved.status_code == 200, reserved.text
    assert _snapshot(client) == (900_000, 3)
    exceeded = _goal(client, name="Deposit", target_cents=2_000_000, initial_allocated_cents=1_000_000, duration_months=6)
    assert exceeded["state"] == "active"
    after = client.get("/api/v1/goals").json()["portfolio"]
    assert after["total_allocated_cents"] == 2_000_000
    assert after["tracked_balance_cents"] == 900_000
    assert after["allocation_exceeds_balance"] is True
    assert "allocation_exceeds_tracked_balance" in after["warnings"]
    dashboard = client.get("/api/v1/dashboard/overview").json()
    names = {item["name"] for item in dashboard["active_goals"]}
    assert names == {"Books", "Travel", "Deposit"}
    archived = client.patch(f"/api/v1/goals/{second['id']}", json={"status": "archived"})
    assert archived.status_code == 200, archived.text
    dashboard_after = client.get("/api/v1/dashboard/overview").json()
    assert second["id"] not in {item["id"] for item in dashboard_after["active_goals"]}
    del account_id


def test_completed_goal_reopens_as_overdue_after_the_deadline(client: TestClient, today: None) -> None:
    del today
    created = _goal(client, name="Due", target_cents=5_000, duration_months=1, initial_allocated_cents=5_000)
    assert created["state"] == "completed"
    set_clock(FixedClock(datetime(2027, 1, 1, 2, 0, tzinfo=timezone.utc)))
    still_complete = client.get(f"/api/v1/goals/{created['id']}").json()
    assert still_complete["state"] == "completed"
    assert still_complete["required_per_month_cents"] == 0
    reopened = client.post(
        f"/api/v1/goals/{created['id']}/allocations",
        json={"delta_cents": -1_000, "allocated_on": "2027-01-01"},
    )
    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["goal"]["state"] == "overdue"
    assert reopened.json()["goal"]["required_per_month_cents"] is None
    assert reopened.json()["goal"]["stored_status"] == "active"
