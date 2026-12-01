from datetime import date
from typing import Literal, cast

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.clock import Clock, get_clock
from app.core.database import get_session
from app.core.errors import AppError
from app.schemas.analytics import (
    ActiveGoalSummary,
    BudgetAlert,
    CategorySpend,
    CoverageNotice,
    DashboardOverview,
    SpendingItem,
    SpendingReport,
    TrendMonth,
    TrendReport,
)
from app.schemas.planning import CashflowForecast
from app.services.goals import active_goal_summaries
from app.services.planning import forecast_cashflow
from app.services.budgets import list_budgets
from app.services.coverage import coverage_report
from app.services.finance import category_totals, full_month_totals, merchant_totals, month_slices, transfer_flows
from app.services.ledger import list_accounts
from app.utils.dates import month_has_ended, month_key, month_of, months_ending, next_month, parse_month
from app.utils.money import ensure_aggregate

router = APIRouter()


def _month_start(month: str) -> date:
    try:
        return parse_month(month)
    except ValueError as exc:
        raise AppError("VALIDATION_ERROR", "Month must be YYYY-MM", 400) from exc


def _require_current_or_past(month_start: date, today: date) -> None:
    if month_start > month_of(today):
        raise AppError("VALIDATION_ERROR", "Reporting month cannot be in the future", 400)


def _require_range(start: date, end_exclusive: date) -> None:
    if end_exclusive <= start:
        raise AppError("VALIDATION_ERROR", "end_date must be after start_date", 400)
    if (end_exclusive - start).days > 366 * 3:
        raise AppError("VALIDATION_ERROR", "Date range cannot exceed 36 months", 400)


@router.get("/dashboard/overview", response_model=DashboardOverview)
def read_overview(
    month: str | None = None,
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> DashboardOverview:
    today = clock.today_hk()
    month_start = _month_start(month) if month else month_of(today)
    _require_current_or_past(month_start, today)
    month_text = month_key(month_start)
    totals = full_month_totals(session, month_start=month_start)
    categories = category_totals(session, start=month_start, end_exclusive=next_month(month_start))
    alerts = [
        BudgetAlert(
            category_id=str(item["category_id"]),
            category_name=str(item["category_name"]),
            status=cast(Literal["warning", "at_limit", "over_budget"], item["status"]),
            spent_cents=cast(int, item["spent_cents"]),
            limit_cents=cast(int, item["limit_cents"]),
            usage_percent=str(item["usage_percent"]),
        )
        for item in list_budgets(session, month_text)
        if item["status"] != "normal"
    ]
    coverage = coverage_report(session, clock, month_text)
    applicable = coverage["applicable"]
    assert isinstance(applicable, list)
    unconfirmed = sum(1 for item in applicable if item["status"] != "confirmed")
    as_of, balances = list_accounts(session, clock)
    tracked = ensure_aggregate(sum(balance for _account, balance in balances))
    return DashboardOverview(
        month=month_text,
        currency="HKD",
        month_partial=not month_has_ended(month_start, today),
        income_cents=totals.income_cents,
        gross_expense_cents=totals.gross_expense_cents,
        refunds_cents=totals.refunds_cents,
        net_expense_cents=totals.net_expense_cents,
        surplus_cents=totals.surplus_cents,
        tracked_balance_cents=tracked,
        balance_as_of=as_of,
        balance_scope="current",
        spending_by_category=[
            CategorySpend(
                category_id=item.category_id,
                name=item.name,
                gross_expense_cents=item.gross_expense_cents,
                refunds_cents=item.refunds_cents,
                net_expense_cents=item.net_expense_cents,
            )
            for item in categories
        ],
        budget_alerts=alerts,
        active_goals=[ActiveGoalSummary.model_validate(item) for item in active_goal_summaries(session, clock)],
        coverage=CoverageNotice(
            month=month_text,
            month_ended=bool(coverage["month_ended"]),
            qualified=bool(coverage["qualified"]),
            unconfirmed_count=unconfirmed,
            applicable_count=len(applicable),
        ),
    )


@router.get("/analytics/spending", response_model=SpendingReport)
def read_spending(
    start_date: date,
    end_date: date,
    group_by: Literal["category", "merchant", "month"] = "category",
    account_id: str | None = None,
    session: Session = Depends(get_session),
) -> SpendingReport:
    _require_range(start_date, end_date)
    flows = transfer_flows(session, start=start_date, end_exclusive=end_date, account_id=account_id)
    items: list[SpendingItem] = []
    truncated = False
    omitted = 0
    if group_by == "category":
        items = [
            SpendingItem(
                key=item.category_id,
                label=item.name,
                income_cents=0,
                gross_expense_cents=item.gross_expense_cents,
                refunds_cents=item.refunds_cents,
                net_expense_cents=item.net_expense_cents,
                surplus_cents=0,
            )
            for item in category_totals(session, start=start_date, end_exclusive=end_date, account_id=account_id)
        ]
    elif group_by == "merchant":
        report = merchant_totals(session, start=start_date, end_exclusive=end_date, account_id=account_id)
        truncated = report.truncated
        omitted = report.omitted_count
        items = [
            SpendingItem(
                key=item.merchant or "none",
                label=item.merchant or "Unknown merchant",
                income_cents=0,
                gross_expense_cents=item.gross_expense_cents,
                refunds_cents=item.refunds_cents,
                net_expense_cents=item.net_expense_cents,
                surplus_cents=0,
            )
            for item in report.items
        ]
    else:
        items = [
            SpendingItem(
                key=item.month,
                label=item.month,
                income_cents=item.totals.income_cents,
                gross_expense_cents=item.totals.gross_expense_cents,
                refunds_cents=item.totals.refunds_cents,
                net_expense_cents=item.totals.net_expense_cents,
                surplus_cents=item.totals.surplus_cents,
            )
            for item in month_slices(session, start=start_date, end_exclusive=end_date, account_id=account_id)
        ]
    return SpendingReport(
        start_date=start_date,
        end_date=end_date,
        group_by=group_by,
        account_id=account_id,
        transfer_in_cents=flows.transfer_in_cents,
        transfer_out_cents=flows.transfer_out_cents,
        truncated=truncated,
        omitted_count=omitted,
        items=items,
    )


@router.get("/analytics/trends", response_model=TrendReport)
def read_trends(
    months: int = Query(default=6, ge=1, le=12),
    end_month: str | None = None,
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> TrendReport:
    today = clock.today_hk()
    end = _month_start(end_month) if end_month else month_of(today)
    _require_current_or_past(end, today)
    items = []
    for month_start in months_ending(end, months):
        totals = full_month_totals(session, month_start=month_start)
        items.append(
            TrendMonth(
                month=month_key(month_start),
                partial=not month_has_ended(month_start, today),
                income_cents=totals.income_cents,
                gross_expense_cents=totals.gross_expense_cents,
                refunds_cents=totals.refunds_cents,
                net_expense_cents=totals.net_expense_cents,
                surplus_cents=totals.surplus_cents,
            )
        )
    return TrendReport(end_month=month_key(end), months=months, items=items)


@router.get("/forecasts/cashflow", response_model=CashflowForecast)
def read_cashflow(
    horizon_months: int = Query(default=6, ge=1, le=12),
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> CashflowForecast:
    return CashflowForecast.model_validate(forecast_cashflow(session, clock, horizon_months))
