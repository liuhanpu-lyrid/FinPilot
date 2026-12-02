import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.agent.tools.budgets import BudgetInput, execute_budget_status
from app.agent.tools.catalog import AccountListInput, CategoryListInput, execute_list_accounts, execute_list_categories
from app.agent.tools.common import (
    ToolOutcome,
    assign_evidence_ids,
    audit_summary,
    failure,
    money_evidence,
    parse_arguments,
    render_tool_content,
    validation_message,
)
from app.agent.tools.planning_tools import (
    ForecastInput,
    GoalInput,
    GoalListInput,
    SimulateInput,
    execute_forecast,
    execute_list_goals,
    execute_saved_goal,
    execute_simulate,
)
from app.agent.tools.snapshot import SnapshotInput, SummarizeInput, execute_snapshot, execute_summarize
from app.agent.tools.transactions import ListTransactionsInput, execute_list_transactions
from app.core.clock import Clock
from app.core.errors import AppError
from app.schemas.agent import Confidence, EvidenceItem, Origin

logger = logging.getLogger(__name__)

ERROR_EVIDENCE: dict[str, tuple[str, Origin, Confidence]] = {
    "baseline_cents": ("reduction_cap_cents", "historical_estimate", "insufficient"),
    "mean_income_cents": ("mean_income_cents", "historical_estimate", "insufficient"),
}


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_model: type[BaseModel]
    execute: Callable[[Session, Clock, Any], ToolOutcome]


@dataclass
class ExecutedTool:
    name: str
    status: str
    duration_ms: int
    arguments: dict[str, Any]
    model_content: str
    evidence: list[EvidenceItem]
    audit: dict[str, Any]
    warnings: list[str]
    assumptions: list[str]
    provider_tool_call_id: str


TOOL_SPECS: list[ToolSpec] = [
    ToolSpec(
        name="get_financial_snapshot",
        description=(
            "Read income, gross expense, refunds, signed net expense, and surplus for an inclusive start date "
            "and exclusive end date. Balances are today's tracked balances, not end-of-period balances. "
            "Transfers are excluded from income and expense. Pass account_id to add that account's transfer flows."
        ),
        input_model=SnapshotInput,
        execute=execute_snapshot,
    ),
    ToolSpec(
        name="list_transactions",
        description=(
            "List up to 100 ledger rows for a bounded period. Descriptions are omitted. "
            "Individual amounts are not a period total when the result is truncated. "
            "Use summarize_spending or get_financial_snapshot for totals."
        ),
        input_model=ListTransactionsInput,
        execute=execute_list_transactions,
    ),
    ToolSpec(
        name="summarize_spending",
        description=(
            "Summarize signed net expense and gross expense by category, month, or merchant. "
            "Merchant results are capped at 20. Category names are labels; category ids are included."
        ),
        input_model=SummarizeInput,
        execute=execute_summarize,
    ),
    ToolSpec(
        name="get_budget_status",
        description=(
            "Read expense-category budgets for one YYYY-MM month, including spent, remaining, usage, and status. "
            "An empty list means no budget was saved. Do not invent a limit."
        ),
        input_model=BudgetInput,
        execute=execute_budget_status,
    ),
    ToolSpec(
        name="forecast_cashflow",
        description=(
            "Forecast 1 to 12 full months with historical_mean_v1. Null amounts mean insufficient confirmed history, "
            "not zero. The opening balance is today's tracked balance."
        ),
        input_model=ForecastInput,
        execute=execute_forecast,
    ),
    ToolSpec(
        name="simulate_savings_plan",
        description=(
            "Simulate a savings target without saving it. monthly_expense_reductions_cents keys must be category ids "
            "from list_categories, not category names. This does not change the ledger or goals."
        ),
        input_model=SimulateInput,
        execute=execute_simulate,
    ),
    ToolSpec(
        name="get_saved_goal",
        description=(
            "Read one saved goal by id, including allocated amount, remaining amount, dynamic months left, "
            "and the required monthly savings. Allocations are reservations, not transfers."
        ),
        input_model=GoalInput,
        execute=execute_saved_goal,
    ),
    ToolSpec(
        name="list_savings_goals",
        description=(
            "List saved goals and the shared historical savings capacity. Individually feasible goals can still "
            "conflict when their monthly requirements are added together."
        ),
        input_model=GoalListInput,
        execute=execute_list_goals,
    ),
    ToolSpec(
        name="list_accounts",
        description="List account ids, names, and current tracked balances. Use the id in later tools.",
        input_model=AccountListInput,
        execute=execute_list_accounts,
    ),
    ToolSpec(
        name="list_categories",
        description=(
            "List category ids and names. Resolve a category name here before filtering or simulating a reduction. "
            "Do not guess an id."
        ),
        input_model=CategoryListInput,
        execute=execute_list_categories,
    ),
]


def tool_definitions() -> list[dict[str, Any]]:
    definitions: list[dict[str, Any]] = []
    for spec in TOOL_SPECS:
        schema = spec.input_model.model_json_schema()
        schema.pop("title", None)
        schema["additionalProperties"] = False
        definitions.append(
            {
                "type": "function",
                "function": {
                    "name": spec.name,
                    "description": spec.description,
                    "parameters": schema,
                    "strict": False,
                },
            }
        )
    return definitions


def known_tool_names() -> set[str]:
    return {spec.name for spec in TOOL_SPECS}


def execute_tool(
    name: str,
    raw_arguments: str,
    *,
    session: Session,
    clock: Clock,
    provider_tool_call_id: str,
    evidence_start: int,
    duration_ms: int = 0,
) -> ExecutedTool:
    spec = next((item for item in TOOL_SPECS if item.name == name), None)
    if spec is None:
        return _executed(name, provider_tool_call_id, {}, failure("UNKNOWN_TOOL", "That tool is not available."), evidence_start, duration_ms)
    try:
        payload = parse_arguments(raw_arguments)
        arguments = spec.input_model.model_validate(payload)
    except AppError as exc:
        return _executed(name, provider_tool_call_id, {}, failure(exc.code, exc.message), evidence_start, duration_ms)
    except ValidationError as exc:
        return _executed(
            name,
            provider_tool_call_id,
            {},
            failure("VALIDATION_ERROR", validation_message(exc)),
            evidence_start,
            duration_ms,
        )
    try:
        outcome = spec.execute(session, clock, arguments)
    except AppError as exc:
        return _executed(
            name,
            provider_tool_call_id,
            arguments.model_dump(mode="json"),
            failure(exc.code, exc.message, _evidence_from_error(name, exc)),
            evidence_start,
            duration_ms,
        )
    except Exception:
        logger.info("tool failed name=%s", name)
        return _executed(
            name,
            provider_tool_call_id,
            {},
            failure("TOOL_FAILED", "The tool could not be completed."),
            evidence_start,
            duration_ms,
        )
    return _executed(
        name,
        provider_tool_call_id,
        arguments.model_dump(mode="json"),
        outcome,
        evidence_start,
        duration_ms,
    )


def _evidence_from_error(name: str, exc: AppError) -> list[EvidenceItem]:
    evidence: list[EvidenceItem] = []
    for key, (metric, origin, confidence) in ERROR_EVIDENCE.items():
        value = exc.details.get(key)
        if isinstance(value, bool) or not isinstance(value, int):
            continue
        evidence.append(
            money_evidence(
                source_tool=name,
                metric=metric,
                amount_cents=value,
                origin=origin,
                confidence=confidence,
                period_label="service_limit",
            )
        )
    return evidence


def _executed(
    name: str,
    provider_tool_call_id: str,
    arguments: dict[str, Any],
    outcome: ToolOutcome,
    evidence_start: int,
    duration_ms: int,
) -> ExecutedTool:
    outcome.evidence = assign_evidence_ids(outcome.evidence, evidence_start)
    content, was_truncated = render_tool_content(outcome)
    return ExecutedTool(
        name=name,
        status="ok" if outcome.ok else "error",
        duration_ms=duration_ms,
        arguments=arguments,
        model_content=content,
        evidence=outcome.evidence,
        audit=audit_summary(outcome, truncated=was_truncated),
        warnings=outcome.warnings,
        assumptions=outcome.assumptions,
        provider_tool_call_id=provider_tool_call_id,
    )
