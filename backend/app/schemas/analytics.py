from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.schemas.common import PositiveCents


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BudgetUpsert(ApiModel):
    limit_cents: PositiveCents


class BudgetItem(ApiModel):
    id: str
    month: str
    category_id: str
    category_name: str
    limit_cents: int
    spent_cents: int
    remaining_cents: int
    usage_percent: str
    status: Literal["normal", "warning", "at_limit", "over_budget"]


class BudgetListResponse(ApiModel):
    month: str
    items: list[BudgetItem]


class CoverageUpdate(ApiModel):
    status: Literal["confirmed", "unconfirmed"]


class CoverageAccount(ApiModel):
    account_id: str
    account_name: str
    status: str
    confirmed_at: datetime | None


class CoverageExcluded(ApiModel):
    account_id: str
    account_name: str
    reason: str


class CoverageReport(ApiModel):
    month: str
    month_ended: bool
    qualified: bool
    applicable: list[CoverageAccount]
    not_applicable: list[CoverageExcluded]


class CategorySpend(ApiModel):
    category_id: str
    name: str
    gross_expense_cents: int
    refunds_cents: int
    net_expense_cents: int


class BudgetAlert(ApiModel):
    category_id: str
    category_name: str
    status: Literal["warning", "at_limit", "over_budget"]
    spent_cents: int
    limit_cents: int
    usage_percent: str


class CoverageNotice(ApiModel):
    month: str
    month_ended: bool
    qualified: bool
    unconfirmed_count: int
    applicable_count: int


class ActiveGoalSummary(ApiModel):
    id: str
    name: str
    state: Literal["active", "completed", "overdue", "archived"]
    deadline_on: date
    target_cents: int
    allocated_cents: int
    remaining_cents: int
    completion_percent: str
    required_per_month_cents: int | None


class DashboardOverview(ApiModel):
    month: str
    currency: Literal["HKD"]
    month_partial: bool
    income_cents: int
    gross_expense_cents: int
    refunds_cents: int
    net_expense_cents: int
    surplus_cents: int
    tracked_balance_cents: int
    balance_as_of: date
    balance_scope: Literal["current"]
    spending_by_category: list[CategorySpend]
    budget_alerts: list[BudgetAlert]
    coverage: CoverageNotice
    active_goals: list[ActiveGoalSummary]


class SpendingItem(ApiModel):
    key: str
    label: str
    income_cents: int
    gross_expense_cents: int
    refunds_cents: int
    net_expense_cents: int
    surplus_cents: int


class SpendingReport(ApiModel):
    start_date: date
    end_date: date
    group_by: Literal["category", "merchant", "month"]
    account_id: str | None
    transfer_in_cents: int
    transfer_out_cents: int
    truncated: bool
    omitted_count: int
    items: list[SpendingItem]


class TrendMonth(ApiModel):
    month: str
    partial: bool
    income_cents: int
    gross_expense_cents: int
    refunds_cents: int
    net_expense_cents: int
    surplus_cents: int


class TrendReport(ApiModel):
    end_month: str
    months: int
    items: list[TrendMonth]
