from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.ledger import Account, Category, Transaction
from app.services.seed import DEFAULT_USER_ID
from app.utils.dates import next_month, overlapping_months
from app.utils.money import ensure_aggregate

MERCHANT_LIMIT = 20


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


@dataclass(frozen=True)
class CategoryTotals:
    category_id: str
    name: str
    direction: str
    gross_expense_cents: int
    refunds_cents: int
    net_expense_cents: int


@dataclass(frozen=True)
class MerchantTotals:
    merchant: str
    gross_expense_cents: int
    refunds_cents: int
    net_expense_cents: int


@dataclass(frozen=True)
class MerchantReport:
    items: list[MerchantTotals]
    truncated: bool
    omitted_count: int


@dataclass(frozen=True)
class TransferFlows:
    transfer_in_cents: int
    transfer_out_cents: int


@dataclass(frozen=True)
class MonthSlice:
    month: str
    start: date
    end_exclusive: date
    totals: PeriodTotals


def category_totals(
    session: Session,
    *,
    start: date,
    end_exclusive: date,
    account_id: str | None = None,
) -> list[CategoryTotals]:
    statement = (
        select(Transaction.category_id, Transaction.kind, func.coalesce(func.sum(Transaction.amount_cents), 0))
        .where(
            Transaction.user_id == DEFAULT_USER_ID,
            Transaction.kind.in_(("expense", "refund")),
            Transaction.category_id.is_not(None),
            Transaction.transacted_on >= start,
            Transaction.transacted_on < end_exclusive,
        )
        .group_by(Transaction.category_id, Transaction.kind)
    )
    if account_id is not None:
        statement = statement.where(Transaction.account_id == account_id)
    buckets: dict[str, dict[str, int]] = {}
    for category_id, kind, total in session.execute(statement):
        entry = buckets.setdefault(str(category_id), {"expense": 0, "refund": 0})
        entry[str(kind)] = int(total or 0)
    results: list[CategoryTotals] = []
    for category_id, amounts in buckets.items():
        category = session.get(Category, category_id)
        expense = amounts.get("expense", 0)
        refunds = amounts.get("refund", 0)
        gross = ensure_aggregate(-expense)
        net = ensure_aggregate(gross - refunds)
        results.append(
            CategoryTotals(
                category_id=category_id,
                name=category.name if category is not None else "Uncategorized",
                direction=category.direction if category is not None else "expense",
                gross_expense_cents=gross,
                refunds_cents=refunds,
                net_expense_cents=net,
            )
        )
    results.sort(key=lambda item: (-item.gross_expense_cents, item.name, item.category_id))
    return results


def merchant_totals(
    session: Session,
    *,
    start: date,
    end_exclusive: date,
    account_id: str | None = None,
    limit: int = MERCHANT_LIMIT,
) -> MerchantReport:
    merchant_key = func.coalesce(Transaction.merchant, "")
    statement = (
        select(merchant_key, Transaction.kind, func.coalesce(func.sum(Transaction.amount_cents), 0))
        .where(
            Transaction.user_id == DEFAULT_USER_ID,
            Transaction.kind.in_(("expense", "refund")),
            Transaction.transacted_on >= start,
            Transaction.transacted_on < end_exclusive,
        )
        .group_by(merchant_key, Transaction.kind)
    )
    if account_id is not None:
        statement = statement.where(Transaction.account_id == account_id)
    buckets: dict[str, dict[str, int]] = {}
    for merchant, kind, total in session.execute(statement):
        label = str(merchant)
        entry = buckets.setdefault(label, {"expense": 0, "refund": 0})
        entry[str(kind)] = int(total or 0)
    ranked: list[MerchantTotals] = []
    for merchant, amounts in buckets.items():
        expense = amounts.get("expense", 0)
        refunds = amounts.get("refund", 0)
        gross = ensure_aggregate(-expense)
        ranked.append(
            MerchantTotals(
                merchant=merchant,
                gross_expense_cents=gross,
                refunds_cents=refunds,
                net_expense_cents=ensure_aggregate(gross - refunds),
            )
        )
    ranked.sort(key=lambda item: (-item.gross_expense_cents, item.merchant))
    omitted = max(0, len(ranked) - limit)
    return MerchantReport(items=ranked[:limit], truncated=omitted > 0, omitted_count=omitted)


def transfer_flows(
    session: Session,
    *,
    start: date,
    end_exclusive: date,
    account_id: str | None = None,
) -> TransferFlows:
    inbound = _sum_signed_transfers(session, start=start, end_exclusive=end_exclusive, account_id=account_id, positive=True)
    outbound = _sum_signed_transfers(session, start=start, end_exclusive=end_exclusive, account_id=account_id, positive=False)
    return TransferFlows(transfer_in_cents=inbound, transfer_out_cents=ensure_aggregate(-outbound))


def _sum_signed_transfers(
    session: Session,
    *,
    start: date,
    end_exclusive: date,
    account_id: str | None,
    positive: bool,
) -> int:
    statement = select(func.coalesce(func.sum(Transaction.amount_cents), 0)).where(
        Transaction.user_id == DEFAULT_USER_ID,
        Transaction.kind == "transfer",
        Transaction.transacted_on >= start,
        Transaction.transacted_on < end_exclusive,
    )
    if positive:
        statement = statement.where(Transaction.amount_cents > 0)
    else:
        statement = statement.where(Transaction.amount_cents < 0)
    if account_id is not None:
        statement = statement.where(Transaction.account_id == account_id)
    return ensure_aggregate(int(session.scalar(statement) or 0))


def month_slices(
    session: Session,
    *,
    start: date,
    end_exclusive: date,
    account_id: str | None = None,
) -> list[MonthSlice]:
    slices: list[MonthSlice] = []
    for month_start in overlapping_months(start, end_exclusive):
        slice_start = max(start, month_start)
        slice_end = min(end_exclusive, next_month(month_start))
        slices.append(
            MonthSlice(
                month=f"{month_start.year:04d}-{month_start.month:02d}",
                start=slice_start,
                end_exclusive=slice_end,
                totals=period_totals(session, start=slice_start, end_exclusive=slice_end, account_id=account_id),
            )
        )
    return slices


def full_month_totals(
    session: Session,
    *,
    month_start: date,
    account_id: str | None = None,
) -> PeriodTotals:
    return period_totals(
        session,
        start=month_start,
        end_exclusive=next_month(month_start),
        account_id=account_id,
    )


def account_balance_cents(session: Session, account: Account, as_of: date) -> int:
    statement = select(func.coalesce(func.sum(Transaction.amount_cents), 0)).where(
        Transaction.account_id == account.id,
        Transaction.transacted_on > account.opening_balance_date,
        Transaction.transacted_on <= as_of,
    )
    posted = int(session.scalar(statement) or 0)
    return ensure_aggregate(account.opening_balance_cents + posted)
