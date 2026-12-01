from dataclasses import asdict, dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import Clock
from app.core.errors import AppError
from app.models.ledger import Category
from app.schemas.planning import SimulationRequest
from app.services.coverage import coverage_report
from app.services.finance import category_totals, full_month_totals
from app.services.goals import allocated_amount, goal_payload, list_goal_rows, measure_goal
from app.services.ledger import list_accounts
from app.services.seed import DEFAULT_USER_ID
from app.utils.dates import month_key, month_of, months_ending, next_month, previous_month
from app.utils.money import ceil_div, ensure_aggregate, mean_cents

HISTORY_ASSUMPTIONS = (
    "Eligible months are the most recent three ended calendar months explicitly confirmed for every full-month account.",
    "Transaction history alone does not make a month eligible.",
    "Missing months inside that three-month window are left out, and older months are not substituted.",
    "A confirmed month with no income, expense, or refund counts as zero surplus.",
    "Monthly surplus is income minus signed net expense, and a refund counts on the refund date.",
    "Historical means are rounded to the nearest cent, with ties away from zero.",
    "Savings allocations are reservations and do not change the ledger or account balances.",
)

FORECAST_ASSUMPTIONS = HISTORY_ASSUMPTIONS + (
    "Forecast months are full calendar months beginning next month.",
    "Cash flow from the as-of date until the first forecast month is assumed to be zero.",
    "The current partial month is outside the historical sample and is not given its own forecast row.",
    "Every forecast month uses the same rounded historical mean surplus.",
    "The opening balance is the tracked balance of every account, including inactive accounts.",
    "Projected balances may be negative. This historical mean is not a machine-learning prediction.",
)

SIMULATION_ASSUMPTIONS = HISTORY_ASSUMPTIONS + (
    "The simulation uses the requested duration and does not read a saved goal deadline.",
    "Each expense reduction is limited to the rounded non-negative mean net expense of that category over the same basis months.",
    "An income decrease is limited to the rounded mean income. An income increase is an assumption supplied for this simulation.",
    "The simulation does not change goals, allocations, transactions, budgets, or coverage.",
    "Feasibility is a comparison with the historical mean, not a guarantee of future savings.",
)

PORTFOLIO_ASSUMPTIONS = HISTORY_ASSUMPTIONS + (
    "Active goals share one monthly savings capacity. Their monthly requirements are added once before that comparison.",
    "A goal can look feasible on its own while the goals are not feasible together.",
    "Overdue goals stay visible and are left out of the monthly requirement total.",
    "Allocated amounts are reservations. They are separate from tracked account balances.",
    "Feasibility is a comparison with the historical mean, not a guarantee of future savings.",
)

TARGET_MET_ASSUMPTION = (
    "The target amount is already covered by the allocated amount. Completion does not depend on historical cash flow."
)


@dataclass(frozen=True)
class BasisMonthRecord:
    month: str
    income_cents: int
    net_expense_cents: int
    surplus_cents: int
    confirmed_zero_activity: bool


@dataclass(frozen=True)
class MissingMonthRecord:
    month: str
    reason: str


@dataclass(frozen=True)
class HistoricalBaseline:
    as_of: date
    window_months: list[str]
    basis_months: list[BasisMonthRecord]
    missing_months: list[MissingMonthRecord]
    sample_size: int
    confidence: str | None
    status: str
    mean_surplus_cents: int | None
    mean_income_cents: int | None


def _guard(value: int) -> int:
    try:
        return ensure_aggregate(value)
    except OverflowError as exc:
        raise AppError("VALIDATION_ERROR", "Amount exceeds the supported range", 400) from exc


def _coverage_rows(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        raise AppError("HTTP_ERROR", "Coverage report was invalid", 500)
    rows: list[dict[str, object]] = []
    for item in value:
        if not isinstance(item, dict):
            raise AppError("HTTP_ERROR", "Coverage report was invalid", 500)
        rows.append({str(key): item[key] for key in item})
    return rows


def _missing_reason(report: dict[str, object]) -> str | None:
    applicable = _coverage_rows(report["applicable"])
    excluded = _coverage_rows(report["not_applicable"])
    if not applicable:
        return "no_applicable_account"
    if any(item.get("reason") == "opens_during_month" for item in excluded):
        return "mid_month_opening"
    if not bool(report["qualified"]):
        return "unconfirmed"
    return None


def historical_baseline(session: Session, clock: Clock) -> HistoricalBaseline:
    as_of = clock.today_hk()
    last_ended = previous_month(month_of(as_of))
    window = months_ending(last_ended, 3)
    basis: list[BasisMonthRecord] = []
    missing: list[MissingMonthRecord] = []
    for month_start in window:
        month = month_key(month_start)
        reason = _missing_reason(coverage_report(session, clock, month))
        if reason is not None:
            missing.append(MissingMonthRecord(month=month, reason=reason))
            continue
        totals = full_month_totals(session, month_start=month_start)
        basis.append(
            BasisMonthRecord(
                month=month,
                income_cents=totals.income_cents,
                net_expense_cents=totals.net_expense_cents,
                surplus_cents=totals.surplus_cents,
                confirmed_zero_activity=(
                    totals.income_cents == 0 and totals.gross_expense_cents == 0 and totals.refunds_cents == 0
                ),
            )
        )
    sample_size = len(basis)
    if sample_size == 0:
        confidence = None
        status = "insufficient_data"
        mean_surplus = None
        mean_income = None
    else:
        confidence = "medium" if sample_size == 3 else "low"
        status = "ok"
        mean_surplus = mean_cents([item.surplus_cents for item in basis])
        mean_income = mean_cents([item.income_cents for item in basis])
    return HistoricalBaseline(
        as_of=as_of,
        window_months=[month_key(month) for month in window],
        basis_months=basis,
        missing_months=missing,
        sample_size=sample_size,
        confidence=confidence,
        status=status,
        mean_surplus_cents=mean_surplus,
        mean_income_cents=mean_income,
    )


def baseline_warning_codes(baseline: HistoricalBaseline) -> list[str]:
    codes: list[str] = []
    if baseline.status == "insufficient_data":
        codes.append("insufficient_data")
    elif baseline.confidence == "low":
        codes.append("low_confidence")
    if baseline.mean_surplus_cents is not None and baseline.mean_surplus_cents < 0:
        codes.append("negative_savings_capacity")
    reasons = {item.reason for item in baseline.missing_months}
    if "mid_month_opening" in reasons:
        codes.append("mid_month_opening_excluded")
    if "unconfirmed" in reasons:
        codes.append("unconfirmed_months_excluded")
    if "no_applicable_account" in reasons:
        codes.append("no_applicable_account")
    if any(item.confirmed_zero_activity for item in baseline.basis_months):
        codes.append("confirmed_zero_activity_included")
    return codes


def _records(baseline: HistoricalBaseline) -> dict[str, object]:
    return {
        "window_months": baseline.window_months,
        "basis_months": [asdict(item) for item in baseline.basis_months],
        "missing_months": [asdict(item) for item in baseline.missing_months],
        "sample_size": baseline.sample_size,
        "confidence": baseline.confidence,
        "status": baseline.status,
    }


def tracked_balance(session: Session, clock: Clock) -> tuple[date, int]:
    as_of, balances = list_accounts(session, clock)
    return as_of, _guard(sum(balance for _account, balance in balances))


@dataclass(frozen=True)
class CategoryBaselineRecord:
    category_id: str
    category_name: str
    mean_net_expense_cents: int
    reduction_cap_cents: int


def category_reduction_baselines(session: Session, baseline: HistoricalBaseline) -> list[CategoryBaselineRecord]:
    categories = session.scalars(
        select(Category)
        .where(
            Category.user_id == DEFAULT_USER_ID,
            Category.direction == "expense",
            Category.is_active.is_(True),
        )
        .order_by(Category.name, Category.id)
    ).all()
    if baseline.sample_size == 0:
        return []
    nets: dict[str, list[int]] = {category.id: [] for category in categories}
    for item in baseline.basis_months:
        year_text, month_text = item.month.split("-")
        month_start = date(int(year_text), int(month_text), 1)
        found = {
            row.category_id: row.net_expense_cents
            for row in category_totals(session, start=month_start, end_exclusive=next_month(month_start))
        }
        for category in categories:
            nets[category.id].append(found.get(category.id, 0))
    results: list[CategoryBaselineRecord] = []
    for category in categories:
        mean_net = mean_cents(nets[category.id])
        results.append(
            CategoryBaselineRecord(
                category_id=category.id,
                category_name=category.name,
                mean_net_expense_cents=mean_net,
                reduction_cap_cents=max(0, mean_net),
            )
        )
    return results


def _require_expense_category(session: Session, category_id: str) -> Category:
    category = session.get(Category, category_id)
    if category is None or category.user_id != DEFAULT_USER_ID or not category.is_active:
        raise AppError("NOT_FOUND", "Category was not found", 404)
    if category.direction != "expense":
        raise AppError("VALIDATION_ERROR", "Expense reductions must use an expense category", 400)
    return category


def forecast_cashflow(session: Session, clock: Clock, horizon_months: int) -> dict[str, object]:
    if not 1 <= horizon_months <= 12:
        raise AppError("VALIDATION_ERROR", "Forecast horizon must be from 1 to 12 months", 400)
    baseline = historical_baseline(session, clock)
    _as_of, opening = tracked_balance(session, clock)
    forecast_start = next_month(month_of(baseline.as_of))
    warnings = baseline_warning_codes(baseline)
    warnings.append("partial_current_month_assumed_zero")
    months: list[dict[str, object]] | None
    if baseline.mean_surplus_cents is None:
        months = None
    else:
        months = []
        cursor = forecast_start
        for step in range(1, horizon_months + 1):
            months.append(
                {
                    "month": month_key(cursor),
                    "expected_surplus_cents": baseline.mean_surplus_cents,
                    "projected_balance_cents": _guard(opening + step * baseline.mean_surplus_cents),
                }
            )
            cursor = next_month(cursor)
    return {
        "as_of": baseline.as_of,
        "method": "historical_mean_v1",
        "horizon_months": horizon_months,
        "mean_surplus_cents": baseline.mean_surplus_cents,
        "opening_balance_cents": opening,
        "forecast_start_month": month_key(forecast_start),
        "months": months,
        "assumptions": list(FORECAST_ASSUMPTIONS),
        "warnings": warnings,
        **_records(baseline),
    }


def simulate_savings(session: Session, clock: Clock, scenario: SimulationRequest) -> dict[str, object]:
    if not 1 <= scenario.duration_months <= 36:
        raise AppError("VALIDATION_ERROR", "Duration must be from 1 to 36 months", 400)
    baseline = historical_baseline(session, clock)
    remaining = max(0, _guard(scenario.target_cents - scenario.already_allocated_cents))
    target_met = remaining == 0
    required = 0 if target_met else ceil_div(remaining, scenario.duration_months)
    if baseline.sample_size == 0 and (
        scenario.monthly_income_adjustment_cents != 0 or scenario.monthly_expense_reductions_cents
    ):
        raise AppError("VALIDATION_ERROR", "Adjustments require eligible historical months", 400)
    reductions: dict[str, int] = {}
    adjusted: int | None
    historical: int | None
    mean_income: int | None
    baselines: list[CategoryBaselineRecord]
    if baseline.sample_size == 0 or baseline.mean_surplus_cents is None or baseline.mean_income_cents is None:
        adjusted = None
        historical = None
        mean_income = None
        baselines = []
        projected = None
        estimated = scenario.already_allocated_cents if target_met else None
        gap = 0 if target_met else None
        feasible = True if target_met else None
    else:
        historical = baseline.mean_surplus_cents
        mean_income = baseline.mean_income_cents
        adjustment = scenario.monthly_income_adjustment_cents
        if adjustment < 0 and -adjustment > mean_income:
            raise AppError(
                "VALIDATION_ERROR",
                "Income decrease exceeds the historical mean income",
                400,
                {"adjustment_cents": adjustment, "mean_income_cents": mean_income},
            )
        baselines = category_reduction_baselines(session, baseline)
        caps = {item.category_id: item.reduction_cap_cents for item in baselines}
        reduction_total = 0
        for category_id in sorted(scenario.monthly_expense_reductions_cents):
            reduction = scenario.monthly_expense_reductions_cents[category_id]
            _require_expense_category(session, category_id)
            cap = caps.get(category_id, 0)
            if reduction > cap:
                raise AppError(
                    "VALIDATION_ERROR",
                    "Expense reduction exceeds the historical category baseline",
                    400,
                    {"category_id": category_id, "reduction_cents": reduction, "baseline_cents": cap},
                )
            reduction_total = _guard(reduction_total + reduction)
            reductions[category_id] = reduction
        adjusted = _guard(historical + adjustment + reduction_total)
        projected = _guard(adjusted * scenario.duration_months)
        estimated = _guard(scenario.already_allocated_cents + projected)
        if target_met:
            gap = 0
            feasible = True
        else:
            gap = max(0, required - max(0, adjusted))
            feasible = adjusted >= required
    assumptions = list(SIMULATION_ASSUMPTIONS)
    if target_met:
        assumptions.append(TARGET_MET_ASSUMPTION)
    warnings = baseline_warning_codes(baseline)
    if adjusted is not None and adjusted < 0 and "negative_savings_capacity" not in warnings:
        warnings.append("negative_savings_capacity")
    if feasible is not None:
        warnings.append("feasibility_is_not_a_guarantee")
    data_period = None
    if baseline.basis_months:
        data_period = {"start_month": baseline.basis_months[0].month, "end_month": baseline.basis_months[-1].month}
    return {
        "target_cents": scenario.target_cents,
        "already_allocated_cents": scenario.already_allocated_cents,
        "remaining_cents": remaining,
        "duration_months": scenario.duration_months,
        "required_per_month_cents": required,
        "target_met": target_met,
        "historical_capacity_cents": historical,
        "mean_income_cents": mean_income,
        "category_baselines": [asdict(item) for item in baselines],
        "monthly_income_adjustment_cents": scenario.monthly_income_adjustment_cents,
        "monthly_expense_reductions_cents": reductions,
        "adjusted_capacity_cents": adjusted,
        "monthly_gap_cents": gap,
        "projected_additional_savings_cents": projected,
        "estimated_total_savings_cents": estimated,
        "feasible": feasible,
        "assumptions": assumptions,
        "warnings": warnings,
        "data_period": data_period,
        "basis_months": [asdict(item) for item in baseline.basis_months],
        "missing_months": [asdict(item) for item in baseline.missing_months],
        "sample_size": baseline.sample_size,
        "confidence": baseline.confidence,
        "status": baseline.status,
    }


def goal_collection(session: Session, clock: Clock, *, include_archived: bool) -> dict[str, object]:
    baseline = historical_baseline(session, clock)
    as_of, tracked = tracked_balance(session, clock)
    active_required = 0
    total_allocated = 0
    overdue_ids: list[str] = []
    any_alone = False
    views: list[dict[str, object]] = []
    for goal in list_goal_rows(session):
        allocated = allocated_amount(session, goal)
        progress = measure_goal(goal, allocated, as_of)
        feasible_alone: bool | None = None
        if progress.state == "active" and progress.required_per_month_cents is not None:
            active_required = _guard(active_required + progress.required_per_month_cents)
            if baseline.mean_surplus_cents is not None:
                feasible_alone = baseline.mean_surplus_cents >= progress.required_per_month_cents
                any_alone = any_alone or feasible_alone
        if progress.state == "overdue":
            overdue_ids.append(goal.id)
        if goal.status != "archived":
            total_allocated = _guard(total_allocated + progress.allocated_cents)
        if include_archived or goal.status != "archived":
            views.append(goal_payload(session, goal, as_of, feasible_alone=feasible_alone))
    if baseline.mean_surplus_cents is None:
        jointly: bool | None = None
        gap: int | None = None
    elif active_required == 0:
        jointly = True
        gap = 0
    else:
        jointly = baseline.mean_surplus_cents >= active_required
        gap = max(0, active_required - max(0, baseline.mean_surplus_cents))
    warnings = baseline_warning_codes(baseline)
    if overdue_ids:
        warnings.append("overdue_goals_excluded")
    allocation_exceeds = total_allocated > tracked and total_allocated > 0
    if allocation_exceeds:
        warnings.append("allocation_exceeds_tracked_balance")
    if jointly is False and any_alone:
        warnings.append("goals_compete_for_capacity")
    if jointly is not None:
        warnings.append("feasibility_is_not_a_guarantee")
    return {
        "goals": views,
        "portfolio": {
            "as_of": as_of,
            "active_required_per_month_cents": active_required,
            "shared_capacity_cents": baseline.mean_surplus_cents,
            "aggregate_gap_cents": gap,
            "jointly_feasible": jointly,
            "overdue_goal_ids": overdue_ids,
            "total_allocated_cents": total_allocated,
            "tracked_balance_cents": tracked,
            "allocation_exceeds_balance": allocation_exceeds,
            "assumptions": list(PORTFOLIO_ASSUMPTIONS),
            "warnings": warnings,
            **_records(baseline),
        },
    }
