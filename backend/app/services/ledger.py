from datetime import date, datetime
from uuid import uuid4

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.core.clock import Clock
from app.core.errors import AppError
from app.models.analytics import AccountMonthCoverage
from app.models.ledger import Account, Category, Transaction
from app.services.coverage import invalidate_account, invalidate_dates
from app.services.finance import account_balance_cents
from app.services.seed import DEFAULT_USER_ID
from app.utils.money import MAX_CENTS

ACCOUNT_TYPES = {"cash", "bank", "other"}
POSTED_KINDS = {"income", "expense", "refund"}


def _now(clock: Clock) -> datetime:
    return clock.now_utc()


def _new_id() -> str:
    return str(uuid4())


def _clean_text(value: str, *, field: str, limit: int) -> str:
    text = value.strip()
    if not text or len(text) > limit:
        raise AppError("VALIDATION_ERROR", f"{field} must be 1-{limit} characters", 400)
    return text


def _optional_merchant(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    if len(text) > 120:
        raise AppError("VALIDATION_ERROR", "merchant must be at most 120 characters", 400)
    return text


def _require_account(session: Session, account_id: str) -> Account:
    account = session.get(Account, account_id)
    if account is None or account.user_id != DEFAULT_USER_ID:
        raise AppError("NOT_FOUND", "Account was not found", 404)
    return account


def _require_category(session: Session, category_id: str) -> Category:
    category = session.get(Category, category_id)
    if category is None or category.user_id != DEFAULT_USER_ID or not category.is_active:
        raise AppError("NOT_FOUND", "Category was not found", 404)
    return category


def _ensure_not_future(transacted_on: date, clock: Clock) -> None:
    if transacted_on > clock.today_hk():
        raise AppError("VALIDATION_ERROR", "Posted dates cannot be in the future", 400)


def _ensure_after_opening(account: Account, transacted_on: date) -> None:
    if transacted_on <= account.opening_balance_date:
        raise AppError(
            "VALIDATION_ERROR",
            "Transactions must be after the account opening date",
            400,
        )


def _review_status(category: Category | None) -> str:
    if category is not None and category.name == "Uncategorized":
        return "needs_review"
    return "confirmed"


def _refunded_cents(session: Session, expense_id: str, *, exclude_id: str | None = None) -> int:
    statement = select(func.coalesce(func.sum(Transaction.amount_cents), 0)).where(
        Transaction.original_transaction_id == expense_id,
        Transaction.kind == "refund",
    )
    if exclude_id is not None:
        statement = statement.where(Transaction.id != exclude_id)
    return int(session.scalar(statement) or 0)


def create_account(
    session: Session,
    *,
    clock: Clock,
    name: str,
    account_type: str,
    opening_balance_cents: int,
    opening_balance_date: date,
) -> Account:
    if account_type not in ACCOUNT_TYPES:
        raise AppError("VALIDATION_ERROR", "Account type must be cash, bank, or other", 400)
    if opening_balance_date > clock.today_hk():
        raise AppError("VALIDATION_ERROR", "Opening date cannot be in the future", 400)
    now = _now(clock)
    account = Account(
        id=_new_id(),
        user_id=DEFAULT_USER_ID,
        name=_clean_text(name, field="name", limit=80),
        type=account_type,
        opening_balance_cents=opening_balance_cents,
        opening_balance_date=opening_balance_date,
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    session.add(account)
    session.flush()
    return account


def update_account(
    session: Session,
    account_id: str,
    *,
    clock: Clock,
    name: str | None = None,
    account_type: str | None = None,
    opening_balance_cents: int | None = None,
    opening_balance_date: date | None = None,
    is_active: bool | None = None,
) -> Account:
    account = _require_account(session, account_id)
    if name is not None:
        account.name = _clean_text(name, field="name", limit=80)
    if account_type is not None:
        if account_type not in ACCOUNT_TYPES:
            raise AppError("VALIDATION_ERROR", "Account type must be cash, bank, or other", 400)
        account.type = account_type
    if opening_balance_date is not None:
        if opening_balance_date > clock.today_hk():
            raise AppError("VALIDATION_ERROR", "Opening date cannot be in the future", 400)
        earliest = session.scalar(
            select(func.min(Transaction.transacted_on)).where(Transaction.account_id == account.id)
        )
        if earliest is not None and opening_balance_date >= earliest:
            raise AppError(
                "VALIDATION_ERROR",
                "Opening date would exclude an existing transaction",
                400,
            )
        account.opening_balance_date = opening_balance_date
    if opening_balance_cents is not None:
        account.opening_balance_cents = opening_balance_cents
    if is_active is not None:
        account.is_active = is_active
    account.updated_at = _now(clock)
    session.flush()
    if opening_balance_cents is not None or opening_balance_date is not None:
        invalidate_account(session, account.id)
    return account


def delete_account(session: Session, account_id: str) -> None:
    account = _require_account(session, account_id)
    has_transactions = session.scalar(
        select(Transaction.id).where(Transaction.account_id == account.id).limit(1)
    )
    if has_transactions is not None:
        raise AppError("CONFLICT", "Accounts with transactions can be deactivated but not deleted", 409)
    session.execute(delete(AccountMonthCoverage).where(AccountMonthCoverage.account_id == account.id))
    session.delete(account)
    session.flush()


def list_accounts(session: Session, clock: Clock) -> tuple[date, list[tuple[Account, int]]]:
    as_of = clock.today_hk()
    accounts = session.scalars(
        select(Account).where(Account.user_id == DEFAULT_USER_ID).order_by(Account.name, Account.id)
    ).all()
    return as_of, [(account, account_balance_cents(session, account, as_of)) for account in accounts]


def create_category(session: Session, *, name: str, direction: str) -> Category:
    if direction not in {"income", "expense"}:
        raise AppError("VALIDATION_ERROR", "Category direction must be income or expense", 400)
    cleaned = _clean_text(name, field="name", limit=80)
    existing = session.scalar(
        select(Category).where(
            Category.user_id == DEFAULT_USER_ID,
            Category.name == cleaned,
            Category.direction == direction,
        )
    )
    if existing is not None:
        raise AppError("CONFLICT", "A category with this name and direction already exists", 409)
    category = Category(
        id=_new_id(),
        user_id=DEFAULT_USER_ID,
        name=cleaned,
        direction=direction,
        is_system=False,
        is_active=True,
    )
    session.add(category)
    session.flush()
    return category


def list_categories(session: Session, direction: str | None) -> list[Category]:
    statement = select(Category).where(Category.user_id == DEFAULT_USER_ID)
    if direction is not None:
        if direction not in {"income", "expense"}:
            raise AppError("VALIDATION_ERROR", "Category direction must be income or expense", 400)
        statement = statement.where(Category.direction == direction)
    return list(session.scalars(statement.order_by(Category.direction, Category.name, Category.id)).all())


def _validate_amount(kind: str, amount_cents: int) -> None:
    if amount_cents == 0 or abs(amount_cents) > MAX_CENTS:
        raise AppError("VALIDATION_ERROR", "Amount must be a non-zero cent value inside the supported range", 400)
    if kind == "expense" and amount_cents >= 0:
        raise AppError("VALIDATION_ERROR", "Expense amounts must be negative", 400)
    if kind in {"income", "refund"} and amount_cents <= 0:
        raise AppError("VALIDATION_ERROR", f"{kind.capitalize()} amounts must be positive", 400)


def _category_for_kind(session: Session, kind: str, category_id: str | None) -> Category:
    if category_id is None:
        raise AppError("VALIDATION_ERROR", "Income and expense transactions require a category", 400)
    category = _require_category(session, category_id)
    expected = "income" if kind == "income" else "expense"
    if category.direction != expected:
        raise AppError("VALIDATION_ERROR", "Category direction does not match the transaction", 400)
    return category


def create_transaction(
    session: Session,
    *,
    clock: Clock,
    account_id: str,
    transacted_on: date,
    kind: str,
    amount_cents: int,
    description: str,
    merchant: str | None,
    category_id: str | None,
    original_transaction_id: str | None,
    external_id: str | None = None,
    classification_source: str = "manual",
    source: str = "manual",
    import_row_id: str | None = None,
) -> Transaction:
    if kind not in POSTED_KINDS:
        raise AppError("VALIDATION_ERROR", "Use the transfer endpoint to create transfers", 400)
    account = _require_account(session, account_id)
    if not account.is_active:
        raise AppError("VALIDATION_ERROR", "New transactions cannot be posted to an inactive account", 400)
    _ensure_not_future(transacted_on, clock)
    _ensure_after_opening(account, transacted_on)
    _validate_amount(kind, amount_cents)
    cleaned_description = _clean_text(description, field="description", limit=500)
    cleaned_merchant = _optional_merchant(merchant)

    category: Category
    original_id: str | None = None
    if kind == "refund":
        if original_transaction_id is None:
            raise AppError("VALIDATION_ERROR", "A refund must reference an expense", 400)
        original = session.get(Transaction, original_transaction_id)
        if (
            original is None
            or original.user_id != DEFAULT_USER_ID
            or original.kind != "expense"
            or original.account_id != account.id
        ):
            raise AppError("VALIDATION_ERROR", "Refunds must reference an expense in the same account", 400)
        if transacted_on < original.transacted_on:
            raise AppError("VALIDATION_ERROR", "A refund cannot be earlier than the original expense", 400)
        if category_id is not None and category_id != original.category_id:
            raise AppError("VALIDATION_ERROR", "Refunds keep the original expense category", 400)
        if original.category_id is None:
            raise AppError("VALIDATION_ERROR", "Original expense has no category", 400)
        category = _require_category(session, original.category_id)
        already_refunded = _refunded_cents(session, original.id)
        if already_refunded + amount_cents > abs(original.amount_cents):
            raise AppError("VALIDATION_ERROR", "Refunds cannot exceed the original expense", 400)
        original_id = original.id
    else:
        if original_transaction_id is not None:
            raise AppError("VALIDATION_ERROR", "Only refunds can reference another transaction", 400)
        category = _category_for_kind(session, kind, category_id)

    if external_id:
        existing_external = session.scalar(
            select(Transaction.id).where(
                Transaction.account_id == account.id,
                Transaction.external_id == external_id,
            )
        )
        if existing_external is not None:
            raise AppError("CONFLICT", "An external id already exists for this account", 409)
    if classification_source not in {"manual", "merchant_rule", "builtin_rule", "llm", "unclassified"}:
        raise AppError("VALIDATION_ERROR", "Unknown classification source", 400)

    now = _now(clock)
    transaction = Transaction(
        id=_new_id(),
        user_id=DEFAULT_USER_ID,
        account_id=account.id,
        transacted_on=transacted_on,
        kind=kind,
        amount_cents=amount_cents,
        merchant=cleaned_merchant,
        description=cleaned_description,
        category_id=category.id,
        classification_source=classification_source,
        review_status=_review_status(category),
        original_transaction_id=original_id,
        transfer_group_id=None,
        external_id=external_id,
        import_row_id=import_row_id,
        source=source,
        created_at=now,
        updated_at=now,
    )
    session.add(transaction)
    session.flush()
    invalidate_dates(session, transaction.account_id, [transaction.transacted_on])
    return transaction


def _revalidate_refunds(session: Session, expense: Transaction) -> None:
    refunds = session.scalars(
        select(Transaction).where(
            Transaction.original_transaction_id == expense.id,
            Transaction.kind == "refund",
        )
    ).all()
    total = 0
    for refund in refunds:
        if refund.transacted_on < expense.transacted_on:
            raise AppError("VALIDATION_ERROR", "Expense date would leave a refund earlier than the expense", 400)
        if refund.account_id != expense.account_id:
            raise AppError("VALIDATION_ERROR", "Refund account no longer matches the expense", 400)
        total += refund.amount_cents
    if total > abs(expense.amount_cents):
        raise AppError("VALIDATION_ERROR", "Expense amount would be smaller than its refunds", 400)


def update_transaction(
    session: Session,
    transaction_id: str,
    *,
    clock: Clock,
    transacted_on: date | None = None,
    amount_cents: int | None = None,
    description: str | None = None,
    merchant: str | None = None,
    merchant_set: bool = False,
    category_id: str | None = None,
) -> Transaction:
    transaction = session.get(Transaction, transaction_id)
    if transaction is None or transaction.user_id != DEFAULT_USER_ID:
        raise AppError("NOT_FOUND", "Transaction was not found", 404)
    if transaction.kind == "transfer":
        raise AppError("CONFLICT", "Transfer legs must be changed through the transfer group", 409)
    previous_on = transaction.transacted_on

    account = _require_account(session, transaction.account_id)
    if transacted_on is not None:
        _ensure_not_future(transacted_on, clock)
        _ensure_after_opening(account, transacted_on)
        transaction.transacted_on = transacted_on
    if amount_cents is not None:
        _validate_amount(transaction.kind, amount_cents)
        transaction.amount_cents = amount_cents
    if description is not None:
        transaction.description = _clean_text(description, field="description", limit=500)
    if merchant_set:
        transaction.merchant = _optional_merchant(merchant)

    if transaction.kind == "refund":
        if category_id is not None and category_id != transaction.category_id:
            raise AppError("VALIDATION_ERROR", "Refunds cannot change category independently", 400)
        original = session.get(Transaction, transaction.original_transaction_id)
        if original is None or original.kind != "expense":
            raise AppError("VALIDATION_ERROR", "Refund no longer references an expense", 400)
        if transaction.transacted_on < original.transacted_on:
            raise AppError("VALIDATION_ERROR", "A refund cannot be earlier than the original expense", 400)
        others = _refunded_cents(session, original.id, exclude_id=transaction.id)
        if others + transaction.amount_cents > abs(original.amount_cents):
            raise AppError("VALIDATION_ERROR", "Refunds cannot exceed the original expense", 400)
    elif category_id is not None:
        category = _category_for_kind(session, transaction.kind, category_id)
        transaction.category_id = category.id
        transaction.classification_source = "manual"
        transaction.review_status = _review_status(category)
        if transaction.kind == "expense":
            linked_refunds = session.scalars(
                select(Transaction).where(Transaction.original_transaction_id == transaction.id)
            ).all()
            changed_at = _now(clock)
            review_status = _review_status(category)
            for refund in linked_refunds:
                refund.category_id = category.id
                refund.classification_source = "manual"
                refund.review_status = review_status
                refund.updated_at = changed_at

    if transaction.kind == "expense":
        _revalidate_refunds(session, transaction)

    transaction.updated_at = _now(clock)
    session.flush()
    touched = [previous_on, transaction.transacted_on]
    if transaction.kind == "expense":
        refund_days = session.scalars(
            select(Transaction.transacted_on).where(Transaction.original_transaction_id == transaction.id)
        ).all()
        touched.extend(refund_days)
    invalidate_dates(session, transaction.account_id, touched)
    return transaction


def delete_transaction(session: Session, transaction_id: str) -> None:
    transaction = session.get(Transaction, transaction_id)
    if transaction is None or transaction.user_id != DEFAULT_USER_ID:
        raise AppError("NOT_FOUND", "Transaction was not found", 404)
    if transaction.kind == "transfer":
        raise AppError("CONFLICT", "Transfer legs must be deleted through the transfer group", 409)
    if transaction.kind == "expense":
        refund = session.scalar(
            select(Transaction.id).where(Transaction.original_transaction_id == transaction.id).limit(1)
        )
        if refund is not None:
            raise AppError("CONFLICT", "Delete the linked refunds before deleting this expense", 409)
    account_id = transaction.account_id
    transacted_on = transaction.transacted_on
    session.delete(transaction)
    session.flush()
    invalidate_dates(session, account_id, [transacted_on])


def get_transaction(session: Session, transaction_id: str) -> Transaction:
    transaction = session.get(Transaction, transaction_id)
    if transaction is None or transaction.user_id != DEFAULT_USER_ID:
        raise AppError("NOT_FOUND", "Transaction was not found", 404)
    return transaction


def list_transactions(
    session: Session,
    *,
    page: int,
    page_size: int,
    start_date: date | None,
    end_date: date | None,
    account_id: str | None,
    category_id: str | None,
    kind: str | None,
    query: str | None,
    sort: str,
    direction: str,
) -> tuple[list[Transaction], int]:
    if sort not in {"transacted_on", "amount_cents"}:
        raise AppError("VALIDATION_ERROR", "sort must be transacted_on or amount_cents", 400)
    if direction not in {"asc", "desc"}:
        raise AppError("VALIDATION_ERROR", "direction must be asc or desc", 400)
    statement = select(Transaction).where(Transaction.user_id == DEFAULT_USER_ID)
    if start_date is not None:
        statement = statement.where(Transaction.transacted_on >= start_date)
    if end_date is not None:
        statement = statement.where(Transaction.transacted_on < end_date)
    if account_id is not None:
        statement = statement.where(Transaction.account_id == account_id)
    if category_id is not None:
        statement = statement.where(Transaction.category_id == category_id)
    if kind is not None:
        if kind not in {"income", "expense", "refund", "transfer"}:
            raise AppError("VALIDATION_ERROR", "Unknown transaction kind", 400)
        statement = statement.where(Transaction.kind == kind)
    if query is not None and query.strip():
        pattern = f"%{query.strip().lower()}%"
        statement = statement.where(
            or_(
                func.lower(Transaction.description).like(pattern),
                func.lower(func.coalesce(Transaction.merchant, "")).like(pattern),
            )
        )
    total = int(session.scalar(select(func.count()).select_from(statement.subquery())) or 0)
    sort_column = Transaction.transacted_on if sort == "transacted_on" else Transaction.amount_cents
    ordering = sort_column.desc() if direction == "desc" else sort_column.asc()
    rows = session.scalars(
        statement.order_by(ordering, Transaction.id.asc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return list(rows), total


def create_transfer(
    session: Session,
    *,
    clock: Clock,
    from_account_id: str,
    to_account_id: str,
    transacted_on: date,
    amount_cents: int,
    description: str,
) -> list[Transaction]:
    if from_account_id == to_account_id:
        raise AppError("VALIDATION_ERROR", "Transfer accounts must be different", 400)
    if amount_cents <= 0 or amount_cents > MAX_CENTS:
        raise AppError("VALIDATION_ERROR", "Transfer amount must be a positive cent value", 400)
    source = _require_account(session, from_account_id)
    destination = _require_account(session, to_account_id)
    if not source.is_active or not destination.is_active:
        raise AppError("VALIDATION_ERROR", "Transfers require two active accounts", 400)
    _ensure_not_future(transacted_on, clock)
    _ensure_after_opening(source, transacted_on)
    _ensure_after_opening(destination, transacted_on)
    cleaned = _clean_text(description, field="description", limit=500)
    now = _now(clock)
    group_id = _new_id()
    legs = [
        Transaction(
            id=_new_id(),
            user_id=DEFAULT_USER_ID,
            account_id=source.id,
            transacted_on=transacted_on,
            kind="transfer",
            amount_cents=-amount_cents,
            merchant=None,
            description=cleaned,
            category_id=None,
            classification_source="manual",
            review_status="confirmed",
            original_transaction_id=None,
            transfer_group_id=group_id,
            external_id=None,
            source="manual",
            created_at=now,
            updated_at=now,
        ),
        Transaction(
            id=_new_id(),
            user_id=DEFAULT_USER_ID,
            account_id=destination.id,
            transacted_on=transacted_on,
            kind="transfer",
            amount_cents=amount_cents,
            merchant=None,
            description=cleaned,
            category_id=None,
            classification_source="manual",
            review_status="confirmed",
            original_transaction_id=None,
            transfer_group_id=group_id,
            external_id=None,
            source="manual",
            created_at=now,
            updated_at=now,
        ),
    ]
    session.add_all(legs)
    session.flush()
    invalidate_dates(session, source.id, [transacted_on])
    invalidate_dates(session, destination.id, [transacted_on])
    return legs


def _transfer_legs(session: Session, group_id: str) -> list[Transaction]:
    legs = list(
        session.scalars(
            select(Transaction)
            .where(Transaction.transfer_group_id == group_id, Transaction.user_id == DEFAULT_USER_ID)
            .order_by(Transaction.amount_cents, Transaction.id)
        ).all()
    )
    if len(legs) != 2 or {leg.kind for leg in legs} != {"transfer"}:
        raise AppError("NOT_FOUND", "Transfer group was not found", 404)
    amounts = sorted(leg.amount_cents for leg in legs)
    if amounts[0] != -amounts[1] or legs[0].transacted_on != legs[1].transacted_on:
        raise AppError("CONFLICT", "Transfer group is inconsistent", 409)
    return legs


def get_transfer(session: Session, group_id: str) -> list[Transaction]:
    return _transfer_legs(session, group_id)


def update_transfer(
    session: Session,
    group_id: str,
    *,
    clock: Clock,
    transacted_on: date | None = None,
    amount_cents: int | None = None,
    description: str | None = None,
) -> list[Transaction]:
    legs = _transfer_legs(session, group_id)
    previous_days = [leg.transacted_on for leg in legs]
    outgoing = next(leg for leg in legs if leg.amount_cents < 0)
    incoming = next(leg for leg in legs if leg.amount_cents > 0)
    next_date = transacted_on or outgoing.transacted_on
    next_amount = amount_cents if amount_cents is not None else abs(outgoing.amount_cents)
    if next_amount <= 0 or next_amount > MAX_CENTS:
        raise AppError("VALIDATION_ERROR", "Transfer amount must be a positive cent value", 400)
    _ensure_not_future(next_date, clock)
    source = _require_account(session, outgoing.account_id)
    destination = _require_account(session, incoming.account_id)
    _ensure_after_opening(source, next_date)
    _ensure_after_opening(destination, next_date)
    now = _now(clock)
    for leg in legs:
        leg.transacted_on = next_date
        leg.updated_at = now
        if description is not None:
            leg.description = _clean_text(description, field="description", limit=500)
    outgoing.amount_cents = -next_amount
    incoming.amount_cents = next_amount
    session.flush()
    invalidate_dates(session, outgoing.account_id, [*previous_days, next_date])
    invalidate_dates(session, incoming.account_id, [*previous_days, next_date])
    return _transfer_legs(session, group_id)


def delete_transfer(session: Session, group_id: str) -> None:
    legs = _transfer_legs(session, group_id)
    touched = [(leg.account_id, leg.transacted_on) for leg in legs]
    for leg in legs:
        session.delete(leg)
    session.flush()
    for account_id, transacted_on in touched:
        invalidate_dates(session, account_id, [transacted_on])
