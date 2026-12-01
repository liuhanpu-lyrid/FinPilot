from datetime import date
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import Clock
from app.core.errors import AppError
from app.models.analytics import Budget
from app.models.ledger import Category
from app.services.finance import period_totals
from app.services.seed import DEFAULT_USER_ID
from app.utils.dates import next_month, parse_month
from app.utils.money import budget_status, ensure_aggregate, usage_percent_text


def parse_budget_month(month: str) -> date:
    try:
        return parse_month(month)
    except ValueError as exc:
        raise AppError("VALIDATION_ERROR", "Month must be YYYY-MM", 400) from exc


def budget_spent_cents(session: Session, *, month: str, category_id: str) -> int:
    month_start = parse_budget_month(month)
    totals = period_totals(
        session,
        start=month_start,
        end_exclusive=next_month(month_start),
        category_id=category_id,
    )
    return max(0, totals.net_expense_cents)


def _category(session: Session, category_id: str) -> Category:
    category = session.get(Category, category_id)
    if category is None or category.user_id != DEFAULT_USER_ID or not category.is_active:
        raise AppError("NOT_FOUND", "Category was not found", 404)
    if category.direction != "expense":
        raise AppError("VALIDATION_ERROR", "Budgets can only use expense categories", 400)
    return category


def list_budgets(session: Session, month: str) -> list[dict[str, object]]:
    parse_budget_month(month)
    rows = session.scalars(
        select(Budget)
        .where(Budget.user_id == DEFAULT_USER_ID, Budget.month == month)
        .order_by(Budget.category_id, Budget.id)
    ).all()
    items: list[dict[str, object]] = []
    for row in rows:
        category = session.get(Category, row.category_id)
        spent = budget_spent_cents(session, month=month, category_id=row.category_id)
        remaining = ensure_aggregate(row.limit_cents - spent)
        items.append(
            {
                "id": row.id,
                "month": row.month,
                "category_id": row.category_id,
                "category_name": category.name if category is not None else "Unknown",
                "limit_cents": row.limit_cents,
                "spent_cents": spent,
                "remaining_cents": remaining,
                "usage_percent": usage_percent_text(spent, row.limit_cents),
                "status": budget_status(spent, row.limit_cents),
            }
        )
    return items


def upsert_budget(
    session: Session,
    *,
    clock: Clock,
    month: str,
    category_id: str,
    limit_cents: int,
) -> dict[str, object]:
    parse_budget_month(month)
    if limit_cents <= 0:
        raise AppError("VALIDATION_ERROR", "Budget limit must be positive", 400)
    category = _category(session, category_id)
    now = clock.now_utc()
    row = session.scalar(
        select(Budget).where(
            Budget.user_id == DEFAULT_USER_ID,
            Budget.month == month,
            Budget.category_id == category.id,
        )
    )
    if row is None:
        row = Budget(
            id=str(uuid4()),
            user_id=DEFAULT_USER_ID,
            month=month,
            category_id=category.id,
            limit_cents=limit_cents,
            created_at=now,
            updated_at=now,
        )
        session.add(row)
    else:
        row.limit_cents = limit_cents
        row.updated_at = now
    session.flush()
    spent = budget_spent_cents(session, month=month, category_id=category.id)
    return {
        "id": row.id,
        "month": row.month,
        "category_id": row.category_id,
        "category_name": category.name,
        "limit_cents": row.limit_cents,
        "spent_cents": spent,
        "remaining_cents": ensure_aggregate(row.limit_cents - spent),
        "usage_percent": usage_percent_text(spent, row.limit_cents),
        "status": budget_status(spent, row.limit_cents),
    }


def delete_budget(session: Session, month: str, category_id: str) -> None:
    parse_budget_month(month)
    row = session.scalar(
        select(Budget).where(
            Budget.user_id == DEFAULT_USER_ID,
            Budget.month == month,
            Budget.category_id == category_id,
        )
    )
    if row is None:
        raise AppError("NOT_FOUND", "Budget was not found", 404)
    session.delete(row)
    session.flush()
