from pydantic import Field, field_validator
from sqlalchemy.orm import Session

from app.agent.tools.common import ToolModel, ToolOutcome, expect_int, expect_str, money_evidence, text_evidence
from app.core.clock import Clock
from app.services.budgets import list_budgets, parse_budget_month
from app.utils.dates import month_key, next_month


class BudgetInput(ToolModel):
    month: str = Field(min_length=7, max_length=7)

    @field_validator("month")
    @classmethod
    def check_month(cls, value: str) -> str:
        parse_budget_month(value)
        return value


def execute_budget_status(session: Session, clock: Clock, arguments: BudgetInput) -> ToolOutcome:
    del clock
    month_start = parse_budget_month(arguments.month)
    items = list_budgets(session, arguments.month)
    evidence = []
    for item in items:
        limit_cents = expect_int(item["limit_cents"], "limit_cents")
        spent_cents = expect_int(item["spent_cents"], "spent_cents")
        remaining_cents = expect_int(item["remaining_cents"], "remaining_cents")
        usage = expect_str(item["usage_percent"], "usage_percent")
        status = expect_str(item["status"], "status")
        label = expect_str(item["category_name"], "category_name")
        evidence.extend(
            [
                money_evidence(
                    source_tool="get_budget_status",
                    metric="budget_limit_cents",
                    amount_cents=limit_cents,
                    origin="ledger",
                    confidence="actual",
                    period_start=month_start,
                    period_end_exclusive=next_month(month_start),
                    period_label=label,
                ),
                money_evidence(
                    source_tool="get_budget_status",
                    metric="budget_spent_cents",
                    amount_cents=spent_cents,
                    origin="ledger",
                    confidence="actual",
                    period_start=month_start,
                    period_end_exclusive=next_month(month_start),
                    period_label=label,
                ),
                money_evidence(
                    source_tool="get_budget_status",
                    metric="budget_remaining_cents",
                    amount_cents=remaining_cents,
                    origin="ledger",
                    confidence="actual",
                    period_start=month_start,
                    period_end_exclusive=next_month(month_start),
                    period_label=label,
                ),
                text_evidence(
                    source_tool="get_budget_status",
                    metric="budget_usage_percent",
                    text_value=usage,
                    unit="percent_text",
                    origin="ledger",
                    confidence="actual",
                    period_label=label,
                ),
                text_evidence(
                    source_tool="get_budget_status",
                    metric="budget_status",
                    text_value=status,
                    unit="text",
                    origin="ledger",
                    confidence="actual",
                    period_label=label,
                ),
            ]
        )
    warnings = [] if items else ["no_budget_for_month"]
    return ToolOutcome(
        ok=True,
        code="OK",
        message="Budget status calculated from the ledger." if items else "No budgets are set for this month.",
        summary={"month": month_key(month_start), "items": items},
        evidence=evidence,
        warnings=warnings,
        assumptions=["Budget spent is never negative. Remaining budget may be negative."],
        row_count=len(items),
    )
