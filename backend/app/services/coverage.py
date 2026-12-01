from collections.abc import Iterable
from datetime import date
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import Clock
from app.core.errors import AppError
from app.models.analytics import AccountMonthCoverage
from app.models.ledger import Account
from app.services.seed import DEFAULT_USER_ID
from app.utils.dates import month_has_ended, month_key, next_month, parse_month


def _month_start(month: str) -> date:
    try:
        return parse_month(month)
    except ValueError as exc:
        raise AppError("VALIDATION_ERROR", "Month must be YYYY-MM", 400) from exc


def account_applies_to_month(account: Account, month_start: date) -> bool:
    return account.opening_balance_date < month_start


def _require_account(session: Session, account_id: str) -> Account:
    account = session.get(Account, account_id)
    if account is None or account.user_id != DEFAULT_USER_ID:
        raise AppError("NOT_FOUND", "Account was not found", 404)
    return account


def coverage_report(session: Session, clock: Clock, month: str) -> dict[str, object]:
    month_start = _month_start(month)
    today = clock.today_hk()
    ended = month_has_ended(month_start, today)
    accounts = session.scalars(
        select(Account).where(Account.user_id == DEFAULT_USER_ID).order_by(Account.name, Account.id)
    ).all()
    stored = {
        row.account_id: row
        for row in session.scalars(
            select(AccountMonthCoverage).where(
                AccountMonthCoverage.user_id == DEFAULT_USER_ID,
                AccountMonthCoverage.month == month,
            )
        ).all()
    }
    applicable: list[dict[str, object]] = []
    not_applicable: list[dict[str, object]] = []
    for account in accounts:
        if account_applies_to_month(account, month_start):
            row = stored.get(account.id)
            applicable.append(
                {
                    "account_id": account.id,
                    "account_name": account.name,
                    "status": row.status if row is not None else "unconfirmed",
                    "confirmed_at": row.confirmed_at if row is not None else None,
                }
            )
        else:
            reason = "not_open" if account.opening_balance_date >= next_month(month_start) else "opens_during_month"
            not_applicable.append(
                {"account_id": account.id, "account_name": account.name, "reason": reason}
            )
    qualified = bool(applicable) and ended and all(item["status"] == "confirmed" for item in applicable)
    return {
        "month": month,
        "month_ended": ended,
        "qualified": qualified,
        "applicable": applicable,
        "not_applicable": not_applicable,
    }


def set_coverage(session: Session, clock: Clock, account_id: str, month: str, status: str) -> dict[str, object]:
    if status not in {"confirmed", "unconfirmed"}:
        raise AppError("VALIDATION_ERROR", "Coverage status must be confirmed or unconfirmed", 400)
    account = _require_account(session, account_id)
    month_start = _month_start(month)
    if not account_applies_to_month(account, month_start):
        raise AppError("VALIDATION_ERROR", "This account does not cover the entire month", 400)
    if status == "confirmed" and not month_has_ended(month_start, clock.today_hk()):
        raise AppError("VALIDATION_ERROR", "Only an ended month can be confirmed", 400)
    row = session.scalar(
        select(AccountMonthCoverage).where(
            AccountMonthCoverage.account_id == account.id,
            AccountMonthCoverage.month == month,
        )
    )
    confirmed_at = clock.now_utc() if status == "confirmed" else None
    if row is None:
        row = AccountMonthCoverage(
            id=str(uuid4()),
            user_id=DEFAULT_USER_ID,
            account_id=account.id,
            month=month,
            status=status,
            confirmed_at=confirmed_at,
        )
        session.add(row)
    else:
        row.status = status
        row.confirmed_at = confirmed_at
    session.flush()
    return coverage_report(session, clock, month)


def invalidate_dates(session: Session, account_id: str, dates: Iterable[date]) -> None:
    months = {month_key(day) for day in dates}
    if not months:
        return
    rows = session.scalars(
        select(AccountMonthCoverage).where(
            AccountMonthCoverage.account_id == account_id,
            AccountMonthCoverage.month.in_(list(months)),
            AccountMonthCoverage.status == "confirmed",
        )
    ).all()
    for row in rows:
        row.status = "unconfirmed"
        row.confirmed_at = None
    if rows:
        session.flush()


def invalidate_account(session: Session, account_id: str) -> None:
    rows = session.scalars(
        select(AccountMonthCoverage).where(
            AccountMonthCoverage.account_id == account_id,
            AccountMonthCoverage.status == "confirmed",
        )
    ).all()
    for row in rows:
        row.status = "unconfirmed"
        row.confirmed_at = None
    if rows:
        session.flush()


def confirm_elapsed_applicable_months(session: Session, clock: Clock, account: Account) -> list[str]:
    today = clock.today_hk()
    opening_month = date(account.opening_balance_date.year, account.opening_balance_date.month, 1)
    cursor = next_month(opening_month)
    confirmed: list[str] = []
    for _ in range(240):
        if not month_has_ended(cursor, today):
            break
        month = month_key(cursor)
        set_coverage(session, clock, account.id, month, "confirmed")
        confirmed.append(month)
        cursor = next_month(cursor)
    return confirmed
