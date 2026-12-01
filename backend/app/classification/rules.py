from datetime import datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.classification.builtin import BUILTIN_RULES
from app.classification.normalize import normalize_text
from app.core.errors import AppError
from app.models.imports import MerchantRule
from app.models.ledger import Category, Transaction
from app.services.seed import DEFAULT_USER_ID, category_key


def _category(session: Session, *, name: str, direction: str) -> Category | None:
    return session.scalar(
        select(Category).where(
            Category.user_id == DEFAULT_USER_ID,
            Category.name == name,
            Category.direction == direction,
            Category.is_active.is_(True),
        )
    )


def classify_text(
    session: Session,
    *,
    kind: str,
    merchant: str | None,
    description: str,
    chosen_category_id: str | None = None,
) -> tuple[str | None, str]:
    direction = "income" if kind == "income" else "expense"
    if chosen_category_id is not None:
        return chosen_category_id, "manual"
    blob = f"{normalize_text(merchant)} {normalize_text(description)}".strip()
    rules = session.scalars(
        select(MerchantRule)
        .where(MerchantRule.user_id == DEFAULT_USER_ID, MerchantRule.is_active.is_(True))
        .order_by(MerchantRule.priority.desc(), MerchantRule.created_at.asc(), MerchantRule.id.asc())
    ).all()
    for rule in rules:
        category = session.get(Category, rule.category_id)
        pattern = normalize_text(rule.merchant_pattern)
        if (
            category is not None
            and category.is_active
            and category.direction == direction
            and pattern
            and pattern in blob
        ):
            return category.id, "merchant_rule"
    for pattern, name, rule_direction in BUILTIN_RULES:
        if rule_direction == direction and pattern in blob:
            category = _category(session, name=name, direction=direction)
            if category is not None:
                return category.id, "builtin_rule"
    fallback = _category(session, name="Uncategorized", direction=direction)
    if fallback is None:
        return category_key(direction, "Uncategorized"), "unclassified"
    return fallback.id, "unclassified"


def list_rules(session: Session) -> list[MerchantRule]:
    return list(
        session.scalars(
            select(MerchantRule)
            .where(MerchantRule.user_id == DEFAULT_USER_ID)
            .order_by(MerchantRule.priority.desc(), MerchantRule.created_at.asc(), MerchantRule.id.asc())
        ).all()
    )


def create_rule(
    session: Session,
    *,
    pattern: str,
    category_id: str,
    priority: int,
    created_at: datetime,
) -> MerchantRule:
    cleaned = normalize_text(pattern)
    if not cleaned:
        raise AppError("VALIDATION_ERROR", "Merchant pattern cannot be empty", 400)
    category = session.get(Category, category_id)
    if category is None or category.user_id != DEFAULT_USER_ID or not category.is_active:
        raise AppError("NOT_FOUND", "Category was not found", 404)
    rule = MerchantRule(
        id=str(uuid4()),
        user_id=DEFAULT_USER_ID,
        merchant_pattern=cleaned,
        category_id=category.id,
        priority=priority,
        is_active=True,
        created_at=created_at,
    )
    session.add(rule)
    session.flush()
    return rule


def update_rule(
    session: Session,
    rule_id: str,
    *,
    pattern: str | None = None,
    category_id: str | None = None,
    priority: int | None = None,
    is_active: bool | None = None,
) -> MerchantRule:
    rule = session.get(MerchantRule, rule_id)
    if rule is None or rule.user_id != DEFAULT_USER_ID:
        raise AppError("NOT_FOUND", "Merchant rule was not found", 404)
    if pattern is not None:
        cleaned = normalize_text(pattern)
        if not cleaned:
            raise AppError("VALIDATION_ERROR", "Merchant pattern cannot be empty", 400)
        rule.merchant_pattern = cleaned
    if category_id is not None:
        category = session.get(Category, category_id)
        if category is None or category.user_id != DEFAULT_USER_ID or not category.is_active:
            raise AppError("NOT_FOUND", "Category was not found", 404)
        rule.category_id = category.id
    if priority is not None:
        rule.priority = priority
    if is_active is not None:
        rule.is_active = is_active
    session.flush()
    return rule


def delete_rule(session: Session, rule_id: str) -> None:
    rule = session.get(MerchantRule, rule_id)
    if rule is None or rule.user_id != DEFAULT_USER_ID:
        raise AppError("NOT_FOUND", "Merchant rule was not found", 404)
    session.delete(rule)
    session.flush()


def reapply_rules(session: Session, transaction: Transaction) -> Transaction:
    if transaction.classification_source == "manual":
        return transaction
    if transaction.kind not in {"income", "expense"}:
        return transaction
    category_id, source = classify_text(
        session,
        kind=transaction.kind,
        merchant=transaction.merchant,
        description=transaction.description,
        chosen_category_id=None,
    )
    transaction.category_id = category_id
    transaction.classification_source = source
    transaction.review_status = "needs_review" if source == "unclassified" else "confirmed"
    return transaction
