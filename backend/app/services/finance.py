from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.ledger import Account, Transaction
from app.services.seed import DEFAULT_USER_ID
from app.utils.money import ensure_aggregate


@dataclass(frozen=True)
class PeriodTotals:
    income_cents: int
    gross_expense_cents: int
    refunds_cents: int
    net_expense_cents: int
    surplus_cents: int


def _sum_kind(
    session: Session,
    *,
    kind: str,
    start: date,
    end_exclusive: date,
    account_id: str | None = None,
    category_id: str | None = None,
) -> int:
    statement = select(func.coalesce(func.sum(Transaction.amount_cents), 0)).where(
        Transaction.user_id == DEFAULT_USER_ID,
        Transaction.kind == kind,
        Transaction.transacted_on >= start,
        Transaction.transacted_on < end_exclusive,
    )
    if account_id is not None:
        statement = statement.where(Transaction.account_id == account_id)
    if category_id is not None:
        statement = statement.where(Transaction.category_id == category_id)
    return ensure_aggregate(int(session.scalar(statement) or 0))


def period_totals(
    session: Session,
    *,
    start: date,
    end_exclusive: date,
    account_id: str | None = None,
    category_id: str | None = None,
) -> PeriodTotals:
    income = _sum_kind(
        session, kind="income", start=start, end_exclusive=end_exclusive, account_id=account_id, category_id=category_id
    )
    expense = _sum_kind(
        session,
        kind="expense",
        start=start,
        end_exclusive=end_exclusive,
        account_id=account_id,
        category_id=category_id,
    )
    refunds = _sum_kind(
        session, kind="refund", start=start, end_exclusive=end_exclusive, account_id=account_id, category_id=category_id
    )
    gross_expense = ensure_aggregate(-expense)
    net_expense = ensure_aggregate(gross_expense - refunds)
    surplus = ensure_aggregate(income - net_expense)
    return PeriodTotals(
        income_cents=income,
        gross_expense_cents=gross_expense,
        refunds_cents=refunds,
        net_expense_cents=net_expense,
        surplus_cents=surplus,
    )


def account_balance_cents(session: Session, account: Account, as_of: date) -> int:
    statement = select(func.coalesce(func.sum(Transaction.amount_cents), 0)).where(
        Transaction.account_id == account.id,
        Transaction.transacted_on > account.opening_balance_date,
        Transaction.transacted_on <= as_of,
    )
    posted = int(session.scalar(statement) or 0)
    return ensure_aggregate(account.opening_balance_cents + posted)
