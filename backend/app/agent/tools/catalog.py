from typing import Literal

from pydantic import field_validator
from sqlalchemy.orm import Session

from app.agent.tools.common import LimitedInput, ToolModel, ToolOutcome, count_evidence, money_evidence, strict_limit
from app.core.clock import Clock
from app.services.ledger import list_accounts, list_categories
from app.utils.money import ensure_aggregate


class AccountListInput(LimitedInput):
    pass


class CategoryListInput(ToolModel):
    direction: Literal["income", "expense"] | None = None
    limit: int = 100

    @field_validator("limit", mode="before")
    @classmethod
    def check_limit(cls, value: object) -> int:
        if value is None:
            return 100
        return strict_limit(value)


def execute_list_accounts(session: Session, clock: Clock, arguments: AccountListInput) -> ToolOutcome:
    as_of, rows = list_accounts(session, clock)
    truncated = len(rows) > arguments.limit
    visible = rows[: arguments.limit]
    tracked = ensure_aggregate(sum(balance for _, balance in rows))
    evidence = [
        count_evidence(
            source_tool="list_accounts",
            metric="account_count",
            count=len(rows),
            period_label=f"as_of:{as_of.isoformat()}",
        ),
        money_evidence(
            source_tool="list_accounts",
            metric="tracked_balance_cents",
            amount_cents=tracked,
            origin="ledger",
            confidence="actual",
            period_label=f"as_of:{as_of.isoformat()}",
        ),
    ]
    accounts = []
    for account, balance in visible:
        accounts.append(
            {
                "id": account.id,
                "name": account.name,
                "type": account.type,
                "is_active": account.is_active,
                "current_balance_cents": balance,
                "balance_as_of": as_of.isoformat(),
            }
        )
        evidence.append(
            money_evidence(
                source_tool="list_accounts",
                metric="current_balance_cents",
                amount_cents=balance,
                origin="ledger",
                confidence="actual",
                period_label=f"as_of:{as_of.isoformat()}:{account.name}",
            )
        )
    warnings = ["result_truncated"] if truncated else []
    return ToolOutcome(
        ok=True,
        code="OK",
        message="Accounts listed.",
        summary={"balance_as_of": as_of.isoformat(), "tracked_balance_cents": tracked, "truncated": truncated, "accounts": accounts},
        evidence=evidence,
        warnings=warnings,
        assumptions=["Balances include inactive accounts unless a later filter removes them."],
        row_count=len(accounts),
    )


def execute_list_categories(session: Session, clock: Clock, arguments: CategoryListInput) -> ToolOutcome:
    del clock
    rows = list_categories(session, arguments.direction)
    truncated = len(rows) > arguments.limit
    visible = rows[: arguments.limit]
    return ToolOutcome(
        ok=True,
        code="OK",
        message="Categories listed. Use the id, not the display name, for simulations.",
        summary={
            "truncated": truncated,
            "categories": [
                {"id": category.id, "name": category.name, "direction": category.direction, "is_active": category.is_active}
                for category in visible
            ],
        },
        evidence=[
            count_evidence(source_tool="list_categories", metric="category_count", count=len(rows)),
        ],
        warnings=["result_truncated"] if truncated else [],
        assumptions=["Category names are labels. Simulations require category ids."],
        row_count=len(visible),
    )
