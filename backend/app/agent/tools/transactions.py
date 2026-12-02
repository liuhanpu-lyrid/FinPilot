from datetime import date, timedelta

from pydantic import Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.tools.common import (
    ToolModel,
    ToolOutcome,
    clip,
    count_evidence,
    ensure_range,
    money_evidence,
    require_account,
    require_category,
    strict_limit,
)
from app.core.clock import Clock
from app.core.errors import AppError
from app.models.ledger import Account, Category
from app.schemas.common import StrictDate
from app.services.ledger import list_transactions
from app.services.seed import DEFAULT_USER_ID


class ListTransactionsInput(ToolModel):
    start_date: StrictDate | None = None
    end_date: StrictDate | None = Field(default=None, description="Exclusive end date.")
    account_id: str | None = Field(default=None, min_length=1, max_length=64)
    category_id: str | None = Field(default=None, min_length=1, max_length=64)
    kind: str | None = None
    query: str | None = Field(default=None, max_length=80)
    limit: int = 20

    @field_validator("kind")
    @classmethod
    def check_kind(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if value not in {"income", "expense", "refund", "transfer"}:
            raise ValueError("kind must be income, expense, refund, or transfer")
        return value

    @field_validator("limit", mode="before")
    @classmethod
    def check_limit(cls, value: object) -> int:
        if value is None:
            return 20
        return strict_limit(value)


def _validate_bounds(start: date | None, end: date | None, today: date) -> None:
    if start is not None and end is not None:
        ensure_range(start, end, today)
        return
    if end is not None and end > today + timedelta(days=1):
        raise AppError("VALIDATION_ERROR", "end_date cannot be after tomorrow in Asia/Hong_Kong", 400)


def execute_list_transactions(session: Session, clock: Clock, arguments: ListTransactionsInput) -> ToolOutcome:
    today = clock.today_hk()
    _validate_bounds(arguments.start_date, arguments.end_date, today)
    require_account(session, arguments.account_id)
    require_category(session, arguments.category_id)
    rows, total = list_transactions(
        session,
        page=1,
        page_size=arguments.limit,
        start_date=arguments.start_date,
        end_date=arguments.end_date,
        account_id=arguments.account_id,
        category_id=arguments.category_id,
        kind=arguments.kind,
        query=arguments.query,
        sort="transacted_on",
        direction="desc",
    )
    categories = {
        category.id: category.name
        for category in session.scalars(select(Category).where(Category.user_id == DEFAULT_USER_ID))
    }
    accounts = {
        account.id: account.name
        for account in session.scalars(select(Account).where(Account.user_id == DEFAULT_USER_ID))
    }
    preview = []
    evidence = [
        count_evidence(
            source_tool="list_transactions",
            metric="matched_count",
            count=total,
            period_start=arguments.start_date,
            period_end_exclusive=arguments.end_date,
        ),
        count_evidence(
            source_tool="list_transactions",
            metric="returned_count",
            count=len(rows),
            period_start=arguments.start_date,
            period_end_exclusive=arguments.end_date,
        ),
    ]
    for row in rows:
        preview.append(
            {
                "id": row.id,
                "transacted_on": row.transacted_on.isoformat(),
                "kind": row.kind,
                "amount_cents": row.amount_cents,
                "category_name": categories.get(row.category_id or "", None),
                "account_name": accounts.get(row.account_id),
                "merchant": clip(row.merchant, 40),
            }
        )
        evidence.append(
            money_evidence(
                source_tool="list_transactions",
                metric="transaction_amount_cents",
                amount_cents=row.amount_cents,
                origin="ledger",
                confidence="actual",
                period_start=row.transacted_on,
                period_end_exclusive=row.transacted_on + timedelta(days=1),
                period_label=row.kind,
            )
        )
    truncated = total > len(rows)
    warnings = ["row_amounts_are_not_a_period_total"]
    if truncated:
        warnings.append("result_truncated")
    return ToolOutcome(
        ok=True,
        code="OK",
        message="Transactions listed without descriptions.",
        summary={
            "matched_count": total,
            "returned_count": len(rows),
            "truncated": truncated,
            "descriptions_omitted": True,
            "rows": preview,
        },
        evidence=evidence,
        warnings=warnings,
        assumptions=["Transaction descriptions are omitted. Merchant text is truncated and untrusted."],
        row_count=len(rows),
    )
