from datetime import date, datetime

from pydantic import Field, field_validator
from sqlalchemy.orm import Session

from app.agent.tools.common import (
    ToolModel,
    ToolOutcome,
    confidence_label,
    expect_int,
    expect_optional_int,
    expect_str,
    money_evidence,
    text_evidence,
)
from app.core.clock import Clock
from app.core.errors import AppError
from app.schemas.agent import EvidenceItem
from app.schemas.common import NonNegativeCents, OpeningCents, PositiveCents, StrictInt
from app.schemas.planning import SimulationRequest
from app.services.goals import goal_detail
from app.services.planning import forecast_cashflow, goal_collection, simulate_savings


class ForecastInput(ToolModel):
    horizon_months: StrictInt = Field(ge=1, le=12)


class SimulateInput(ToolModel):
    target_cents: PositiveCents
    already_allocated_cents: NonNegativeCents = 0
    duration_months: StrictInt = Field(ge=1, le=36)
    monthly_income_adjustment_cents: OpeningCents = 0
    monthly_expense_reductions_cents: dict[str, PositiveCents] = Field(default_factory=dict)


class GoalInput(ToolModel):
    goal_id: str = Field(min_length=1, max_length=64)


class GoalListInput(ToolModel):
    include_archived: bool = False

    @field_validator("include_archived", mode="before")
    @classmethod
    def reject_non_bool(cls, value: object) -> bool:
        if not isinstance(value, bool):
            raise ValueError("include_archived must be a boolean")
        return value


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def execute_forecast(session: Session, clock: Clock, arguments: ForecastInput) -> ToolOutcome:
    payload = forecast_cashflow(session, clock, arguments.horizon_months)
    confidence = confidence_label(payload.get("confidence"), payload.get("status"))
    assumptions = _string_list(payload.get("assumptions"))
    warnings = _string_list(payload.get("warnings"))
    mean = expect_optional_int(payload.get("mean_surplus_cents"), "mean_surplus_cents")
    opening = expect_int(payload.get("opening_balance_cents"), "opening_balance_cents")
    raw_as_of = payload.get("as_of")
    if isinstance(raw_as_of, date):
        as_of = raw_as_of.isoformat()
    elif isinstance(raw_as_of, str):
        as_of = raw_as_of
    else:
        raise AppError("HTTP_ERROR", "Financial service returned an invalid as_of", 500)
    evidence = [
        money_evidence(
            source_tool="forecast_cashflow",
            metric="mean_surplus_cents",
            amount_cents=mean,
            origin="historical_estimate",
            confidence=confidence,
            period_label="historical_mean_v1",
            assumptions=assumptions,
            warnings=warnings,
        ),
        money_evidence(
            source_tool="forecast_cashflow",
            metric="opening_balance_cents",
            amount_cents=opening,
            origin="ledger",
            confidence="actual",
            period_label=f"as_of:{as_of}",
        ),
    ]
    months = payload.get("months")
    month_rows: list[dict[str, object]] = []
    if months is None:
        warnings = [*warnings, "insufficient_data"]
    elif isinstance(months, list):
        for row in months:
            if not isinstance(row, dict):
                continue
            month = expect_str(row.get("month"), "month")
            expected = expect_int(row.get("expected_surplus_cents"), "expected_surplus_cents")
            projected = expect_int(row.get("projected_balance_cents"), "projected_balance_cents")
            month_rows.append(
                {
                    "month": month,
                    "expected_surplus_cents": expected,
                    "projected_balance_cents": projected,
                }
            )
            evidence.append(
                money_evidence(
                    source_tool="forecast_cashflow",
                    metric="expected_surplus_cents",
                    amount_cents=expected,
                    origin="historical_estimate",
                    confidence=confidence,
                    period_label=month,
                )
            )
            evidence.append(
                money_evidence(
                    source_tool="forecast_cashflow",
                    metric="projected_balance_cents",
                    amount_cents=projected,
                    origin="historical_estimate",
                    confidence=confidence,
                    period_label=month,
                )
            )
    else:
        raise AppError("HTTP_ERROR", "Financial service returned an invalid forecast", 500)
    return ToolOutcome(
        ok=True,
        code="OK",
        message="Forecast copied from the historical mean service.",
        summary={
            "method": "historical_mean_v1",
            "status": payload.get("status"),
            "confidence": payload.get("confidence"),
            "sample_size": payload.get("sample_size"),
            "mean_surplus_cents": mean,
            "opening_balance_cents": opening,
            "forecast_start_month": payload.get("forecast_start_month"),
            "months": month_rows,
            "basis_months": payload.get("basis_months"),
            "missing_months": payload.get("missing_months"),
            "as_of": as_of,
        },
        evidence=evidence,
        warnings=warnings,
        assumptions=assumptions,
    )


def execute_simulate(session: Session, clock: Clock, arguments: SimulateInput) -> ToolOutcome:
    scenario = SimulationRequest(
        target_cents=arguments.target_cents,
        already_allocated_cents=arguments.already_allocated_cents,
        duration_months=arguments.duration_months,
        monthly_income_adjustment_cents=arguments.monthly_income_adjustment_cents,
        monthly_expense_reductions_cents=arguments.monthly_expense_reductions_cents,
    )
    payload = simulate_savings(session, clock, scenario)
    confidence = confidence_label(payload.get("confidence"), payload.get("status"))
    assumptions = _string_list(payload.get("assumptions"))
    warnings = _string_list(payload.get("warnings"))
    evidence = [
        money_evidence(
            source_tool="simulate_savings_plan",
            metric="target_cents",
            amount_cents=expect_int(payload.get("target_cents"), "target_cents"),
            origin="user_assumption",
            confidence="not_applicable",
            period_label="scenario",
        ),
        money_evidence(
            source_tool="simulate_savings_plan",
            metric="already_allocated_cents",
            amount_cents=expect_int(payload.get("already_allocated_cents"), "already_allocated_cents"),
            origin="user_assumption",
            confidence="not_applicable",
            period_label="scenario",
        ),
        money_evidence(
            source_tool="simulate_savings_plan",
            metric="required_per_month_cents",
            amount_cents=expect_int(payload.get("required_per_month_cents"), "required_per_month_cents"),
            origin="simulation",
            confidence=confidence,
            period_label="scenario",
        ),
        money_evidence(
            source_tool="simulate_savings_plan",
            metric="historical_capacity_cents",
            amount_cents=expect_optional_int(payload.get("historical_capacity_cents"), "historical_capacity_cents"),
            origin="historical_estimate",
            confidence=confidence,
            period_label="historical_mean_v1",
        ),
        money_evidence(
            source_tool="simulate_savings_plan",
            metric="adjusted_capacity_cents",
            amount_cents=expect_optional_int(payload.get("adjusted_capacity_cents"), "adjusted_capacity_cents"),
            origin="simulation",
            confidence=confidence,
            period_label="scenario",
        ),
        money_evidence(
            source_tool="simulate_savings_plan",
            metric="monthly_gap_cents",
            amount_cents=expect_optional_int(payload.get("monthly_gap_cents"), "monthly_gap_cents"),
            origin="simulation",
            confidence=confidence,
            period_label="scenario",
        ),
    ]
    reductions = payload.get("monthly_expense_reductions_cents")
    if isinstance(reductions, dict):
        for category_id, amount in reductions.items():
            evidence.append(
                money_evidence(
                    source_tool="simulate_savings_plan",
                    metric="expense_reduction_cents",
                    amount_cents=expect_int(amount, "expense_reduction_cents"),
                    origin="user_assumption",
                    confidence="not_applicable",
                    period_label=str(category_id),
                )
            )
    feasible = payload.get("feasible")
    feasible_text = "" if feasible is None else "true" if feasible is True else "false"
    evidence.append(
        text_evidence(
            source_tool="simulate_savings_plan",
            metric="feasible",
            text_value=feasible_text,
            unit="boolean",
            origin="simulation",
            confidence="insufficient" if feasible is None else confidence,
            period_label="scenario",
        )
    )
    return ToolOutcome(
        ok=True,
        code="OK",
        message="Simulation calculated without saving.",
        summary={key: _jsonable(value) for key, value in payload.items()},
        evidence=evidence,
        warnings=warnings,
        assumptions=assumptions,
    )


def execute_saved_goal(session: Session, clock: Clock, arguments: GoalInput) -> ToolOutcome:
    payload = goal_detail(session, clock, arguments.goal_id)
    allocations = payload.get("allocations")
    allocation_rows = allocations if isinstance(allocations, list) else []
    trimmed = allocation_rows[:20]
    evidence = []
    for metric in ("target_cents", "allocated_cents", "remaining_cents", "required_per_month_cents"):
        amount = (
            expect_optional_int(payload.get(metric), metric)
            if metric == "required_per_month_cents"
            else expect_int(payload.get(metric), metric)
        )
        evidence.append(
            money_evidence(
                source_tool="get_saved_goal",
                metric=metric,
                amount_cents=amount,
                origin="ledger",
                confidence="actual",
                period_label=expect_str(payload.get("name"), "name"),
            )
        )
    summary = {key: _jsonable(value) for key, value in payload.items() if key != "allocations"}
    summary["allocations"] = [_jsonable(item) for item in trimmed]
    summary["allocations_truncated"] = len(allocation_rows) > 20
    return ToolOutcome(
        ok=True,
        code="OK",
        message="Saved goal loaded.",
        summary=summary,
        evidence=evidence,
        warnings=["allocations_truncated"] if len(allocation_rows) > 20 else [],
        assumptions=["Required monthly savings uses the saved deadline and the Hong Kong as-of date."],
        row_count=1,
    )


def execute_list_goals(session: Session, clock: Clock, arguments: GoalListInput) -> ToolOutcome:
    payload = goal_collection(session, clock, include_archived=arguments.include_archived)
    goals = payload.get("goals")
    portfolio = payload.get("portfolio")
    if not isinstance(goals, list) or not isinstance(portfolio, dict):
        raise AppError("HTTP_ERROR", "Financial service returned an invalid goal collection", 500)
    truncated = len(goals) > 100
    visible = goals[:100]
    confidence = confidence_label(portfolio.get("confidence"), portfolio.get("status"))
    assumptions = _string_list(portfolio.get("assumptions"))
    warnings = _string_list(portfolio.get("warnings"))
    if truncated:
        warnings.append("result_truncated")
    evidence: list[EvidenceItem] = []
    goal_rows: list[dict[str, object]] = []
    for goal in visible:
        if not isinstance(goal, dict):
            continue
        name = expect_str(goal.get("name"), "name")
        goal_rows.append(
            {
                "id": goal.get("id"),
                "name": name,
                "state": goal.get("state"),
                "target_cents": goal.get("target_cents"),
                "allocated_cents": goal.get("allocated_cents"),
                "remaining_cents": goal.get("remaining_cents"),
                "required_per_month_cents": goal.get("required_per_month_cents"),
                "deadline_on": _jsonable(goal.get("deadline_on")),
                "feasible_alone": goal.get("feasible_alone"),
            }
        )
        for metric in ("target_cents", "allocated_cents", "remaining_cents"):
            evidence.append(
                money_evidence(
                    source_tool="list_savings_goals",
                    metric=metric,
                    amount_cents=expect_int(goal.get(metric), metric),
                    origin="ledger",
                    confidence="actual",
                    period_label=name,
                )
            )
        required = goal.get("required_per_month_cents")
        if required is not None:
            evidence.append(
                money_evidence(
                    source_tool="list_savings_goals",
                    metric="required_per_month_cents",
                    amount_cents=expect_int(required, "required_per_month_cents"),
                    origin="ledger",
                    confidence="actual",
                    period_label=name,
                )
            )
    shared = expect_optional_int(portfolio.get("shared_capacity_cents"), "shared_capacity_cents")
    evidence.append(
        money_evidence(
            source_tool="list_savings_goals",
            metric="shared_capacity_cents",
            amount_cents=shared,
            origin="historical_estimate",
            confidence=confidence,
            period_label="shared_historical_capacity",
            assumptions=assumptions,
            warnings=warnings,
        )
    )
    evidence.append(
        money_evidence(
            source_tool="list_savings_goals",
            metric="active_required_per_month_cents",
            amount_cents=expect_int(portfolio.get("active_required_per_month_cents"), "active_required_per_month_cents"),
            origin="ledger",
            confidence="actual",
            period_label="active_goals",
        )
    )
    evidence.append(
        money_evidence(
            source_tool="list_savings_goals",
            metric="aggregate_gap_cents",
            amount_cents=expect_optional_int(portfolio.get("aggregate_gap_cents"), "aggregate_gap_cents"),
            origin="historical_estimate",
            confidence=confidence,
            period_label="shared_historical_capacity",
        )
    )
    return ToolOutcome(
        ok=True,
        code="OK",
        message="Savings goals loaded.",
        summary={
            "goals": goal_rows,
            "truncated": truncated,
            "portfolio": {key: _jsonable(value) for key, value in portfolio.items()},
        },
        evidence=evidence,
        warnings=warnings,
        assumptions=assumptions,
        row_count=len(goal_rows),
    )


def _jsonable(value: object) -> object:
    if value is None or isinstance(value, (str, int, bool)):
        return value
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    return str(value)
