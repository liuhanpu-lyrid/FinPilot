from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.core.clock import FixedClock, set_clock
from app.services.seed import category_key


@pytest.fixture
def today(database_url: str) -> None:
    del database_url
    set_clock(FixedClock(datetime(2026, 12, 1, 2, 0, tzinfo=timezone.utc)))


def _account(client: TestClient, name: str, opening_date: str = "2026-08-31") -> str:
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


def _post(client: TestClient, **payload: object) -> dict[str, object]:
    response = client.post("/api/v1/transactions", json=payload)
    assert response.status_code == 201, response.text
    body = response.json()
    assert isinstance(body, dict)
    return body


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


def test_fin01_cross_month_refund_is_signed_and_budget_spent_is_zero(client: TestClient, today: None) -> None:
    del today
    account_id = _account(client, "Refund Bank")
    dining = category_key("expense", "Dining")
    _post(
        client,
        account_id=account_id,
        transacted_on="2026-09-15",
        kind="expense",
        amount_cents=-100000,
        description="Meal",
        category_id=dining,
    )
    _post(
        client,
        account_id=account_id,
        transacted_on="2026-10-02",
        kind="refund",
        amount_cents=100000,
        description="Meal refund",
        original_transaction_id=client.get("/api/v1/transactions?page_size=1").json()["items"][0]["id"],
    )
    october = client.get("/api/v1/dashboard/overview?month=2026-10")
    assert october.status_code == 200, october.text
    body = october.json()
    assert body["income_cents"] == 0
    assert body["gross_expense_cents"] == 0
    assert body["refunds_cents"] == 100000
    assert body["net_expense_cents"] == -100000
    assert body["surplus_cents"] == 100000
    assert body["balance_scope"] == "current"
    assert body["balance_as_of"] == "2026-12-01"
    assert body["tracked_balance_cents"] == 0
    budget = client.put(f"/api/v1/budgets/2026-10/{dining}", json={"limit_cents": 100000})
    assert budget.status_code == 200, budget.text
    assert budget.json()["spent_cents"] == 0
    assert budget.json()["status"] == "normal"
    september = client.get("/api/v1/dashboard/overview?month=2026-09").json()
    assert september["gross_expense_cents"] == 100000
    assert september["refunds_cents"] == 0
    assert september["net_expense_cents"] == 100000


def test_transfers_are_excluded_from_income_and_expense(client: TestClient, today: None) -> None:
    del today
    first = _account(client, "Cash A")
    second = _account(client, "Cash B")
    _post(
        client,
        account_id=first,
        transacted_on="2026-09-03",
        kind="expense",
        amount_cents=-20000,
        description="Snack",
        category_id=category_key("expense", "Dining"),
    )
    transfer = client.post(
        "/api/v1/transfers",
        json={
            "from_account_id": first,
            "to_account_id": second,
            "transacted_on": "2026-09-04",
            "amount_cents": 50000,
            "description": "Move cash",
        },
    )
    assert transfer.status_code == 201, transfer.text
    overview = client.get("/api/v1/dashboard/overview?month=2026-09").json()
    assert overview["income_cents"] == 0
    assert overview["gross_expense_cents"] == 20000
    assert overview["net_expense_cents"] == 20000
    assert overview["surplus_cents"] == -20000
    assert overview["surplus_cents"] == overview["income_cents"] - overview["net_expense_cents"]
    assert overview["tracked_balance_cents"] == -20000
    accounts = {item["name"]: item for item in client.get("/api/v1/accounts").json()["accounts"]}
    assert accounts["Cash A"]["current_balance_cents"] == -70000
    assert accounts["Cash B"]["current_balance_cents"] == 50000
    filtered = client.get(f"/api/v1/analytics/spending?start_date=2026-09-01&end_date=2026-10-01&account_id={first}")
    assert filtered.status_code == 200, filtered.text
    assert filtered.json()["transfer_out_cents"] == 50000
    assert filtered.json()["transfer_in_cents"] == 0
    assert filtered.json()["items"][0]["gross_expense_cents"] == 20000


def test_month_boundary_empty_dataset_and_uncategorized(client: TestClient, today: None) -> None:
    del today
    empty = client.get("/api/v1/dashboard/overview?month=2026-09")
    assert empty.status_code == 200, empty.text
    assert empty.json()["income_cents"] == 0
    assert empty.json()["gross_expense_cents"] == 0
    assert empty.json()["net_expense_cents"] == 0
    assert empty.json()["surplus_cents"] == 0
    assert empty.json()["spending_by_category"] == []
    account_id = _account(client, "Boundary")
    _post(
        client,
        account_id=account_id,
        transacted_on="2026-09-30",
        kind="expense",
        amount_cents=-100,
        description="Last day",
        category_id=category_key("expense", "Uncategorized"),
    )
    _post(
        client,
        account_id=account_id,
        transacted_on="2026-10-01",
        kind="expense",
        amount_cents=-200,
        description="First day",
        category_id=category_key("expense", "Dining"),
    )
    september = client.get("/api/v1/analytics/spending?start_date=2026-09-01&end_date=2026-10-01&group_by=category")
    assert september.status_code == 200, september.text
    assert september.json()["items"] == [
        {
            "key": category_key("expense", "Uncategorized"),
            "label": "Uncategorized",
            "income_cents": 0,
            "gross_expense_cents": 100,
            "refunds_cents": 0,
            "net_expense_cents": 100,
            "surplus_cents": 0,
        }
    ]
    october = client.get("/api/v1/dashboard/overview?month=2026-10").json()
    assert october["gross_expense_cents"] == 200
    assert october["net_expense_cents"] == 200


def test_merchant_summary_orders_by_gross_expense_and_truncates(client: TestClient, today: None) -> None:
    del today
    account_id = _account(client, "Merchants")
    for index in range(21):
        _post(
            client,
            account_id=account_id,
            transacted_on="2026-09-06",
            kind="expense",
            amount_cents=-(index + 1) * 100,
            description=f"Shop {index}",
            merchant=f"Shop {index:02d}",
            category_id=category_key("expense", "Shopping"),
        )
    report = client.get("/api/v1/analytics/spending?start_date=2026-09-01&end_date=2026-10-01&group_by=merchant")
    assert report.status_code == 200, report.text
    body = report.json()
    assert body["truncated"] is True
    assert body["omitted_count"] == 1
    assert len(body["items"]) == 20
    assert body["items"][0]["gross_expense_cents"] == 2100
    assert body["items"][0]["net_expense_cents"] == 2100


def test_trends_mark_the_current_month_partial_and_keep_signed_identity(client: TestClient, today: None) -> None:
    del today
    account_id = _account(client, "Trend")
    _post(
        client,
        account_id=account_id,
        transacted_on="2026-11-02",
        kind="income",
        amount_cents=5000,
        description="Gift",
        category_id=category_key("income", "Other Income"),
    )
    trends = client.get("/api/v1/analytics/trends?months=2&end_month=2026-12")
    assert trends.status_code == 200, trends.text
    body = trends.json()
    assert [item["month"] for item in body["items"]] == ["2026-11", "2026-12"]
    assert body["items"][0]["partial"] is False
    assert body["items"][1]["partial"] is True
    november = body["items"][0]
    assert november["income_cents"] - november["net_expense_cents"] == november["surplus_cents"]
    assert november["income_cents"] == 5000


def test_demo_cross_month_refund_matches_an_independent_transaction_sum(client: TestClient, today: None) -> None:
    del today
    created = client.post("/api/v1/demo/initialize", json={"confirm": True})
    assert created.status_code == 200, created.text
    items = _all_transactions(client)
    by_id = {str(item["id"]): item for item in items}
    cross = next(
        item
        for item in items
        if item["kind"] == "refund"
        and str(item["transacted_on"])[:7] != str(by_id[str(item["original_transaction_id"])]["transacted_on"])[:7]
    )
    month = str(cross["transacted_on"])[:7]
    month_items = [item for item in items if str(item["transacted_on"]).startswith(month)]
    income = sum(int(item["amount_cents"]) for item in month_items if item["kind"] == "income")
    gross = -sum(int(item["amount_cents"]) for item in month_items if item["kind"] == "expense")
    refunds = sum(int(item["amount_cents"]) for item in month_items if item["kind"] == "refund")
    net = gross - refunds
    overview = client.get(f"/api/v1/dashboard/overview?month={month}").json()
    assert overview["income_cents"] == income
    assert overview["gross_expense_cents"] == gross
    assert overview["refunds_cents"] == refunds
    assert overview["net_expense_cents"] == net
    assert overview["surplus_cents"] == income - net
    assert refunds > 0
    assert overview["tracked_balance_cents"] == sum(int(item["amount_cents"]) for item in items)
