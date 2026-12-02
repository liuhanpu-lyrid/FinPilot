from datetime import date

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.core.clock import Clock, get_clock
from app.core.config import get_settings
from app.core.database import get_session
from app.models.ledger import Transaction
from app.schemas.ledger import (
    AccountCreate,
    AccountListResponse,
    AccountResponse,
    AccountUpdate,
    CategoryCreate,
    CategoryListResponse,
    CategoryResponse,
    SettingsResponse,
    TransactionCreate,
    TransactionListResponse,
    TransactionResponse,
    TransactionUpdate,
    TransferCreate,
    TransferResponse,
    TransferUpdate,
)
from app.services import ledger
from app.services.seed import ensure_reference_data
from app.utils.money import ensure_aggregate

router = APIRouter()


def _account_response(account: object, balance: int, as_of: date) -> AccountResponse:
    return AccountResponse(
        id=account.id,  # type: ignore[attr-defined]
        name=account.name,  # type: ignore[attr-defined]
        type=account.type,  # type: ignore[attr-defined]
        opening_balance_cents=account.opening_balance_cents,  # type: ignore[attr-defined]
        opening_balance_date=account.opening_balance_date,  # type: ignore[attr-defined]
        is_active=account.is_active,  # type: ignore[attr-defined]
        current_balance_cents=balance,
        balance_as_of=as_of,
    )


def _transaction_response(transaction: Transaction) -> TransactionResponse:
    return TransactionResponse.model_validate(transaction, from_attributes=True)


def _transfer_response(legs: list[Transaction]) -> TransferResponse:
    outgoing = next(leg for leg in legs if leg.amount_cents < 0)
    incoming = next(leg for leg in legs if leg.amount_cents > 0)
    return TransferResponse(
        transfer_group_id=outgoing.transfer_group_id or "",
        from_account_id=outgoing.account_id,
        to_account_id=incoming.account_id,
        transacted_on=outgoing.transacted_on,
        amount_cents=incoming.amount_cents,
        description=outgoing.description,
        leg_ids=[leg.id for leg in legs],
    )


@router.get("/settings", response_model=SettingsResponse)
def read_settings(session: Session = Depends(get_session)) -> SettingsResponse:
    settings = get_settings()
    user = ensure_reference_data(session)
    return SettingsResponse(
        display_name=user.display_name,
        currency=user.currency,
        timezone=user.timezone,
        model_configured=settings.model_configured,
        model_availability=settings.llm_availability(),
        llm_provider=settings.llm_provider,
        llm_model=settings.llm_model,
    )


@router.get("/accounts", response_model=AccountListResponse)
def read_accounts(
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> AccountListResponse:
    as_of, rows = ledger.list_accounts(session, clock)
    accounts = [_account_response(account, balance, as_of) for account, balance in rows]
    tracked = ensure_aggregate(sum(item.current_balance_cents for item in accounts))
    return AccountListResponse(balance_as_of=as_of, tracked_balance_cents=tracked, accounts=accounts)


@router.post("/accounts", response_model=AccountResponse, status_code=201)
def create_account(
    payload: AccountCreate,
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> AccountResponse:
    account = ledger.create_account(
        session,
        clock=clock,
        name=payload.name,
        account_type=payload.type,
        opening_balance_cents=payload.opening_balance_cents,
        opening_balance_date=payload.opening_balance_date,
    )
    return _account_response(account, account.opening_balance_cents, clock.today_hk())


@router.patch("/accounts/{account_id}", response_model=AccountResponse)
def update_account(
    account_id: str,
    payload: AccountUpdate,
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> AccountResponse:
    account = ledger.update_account(
        session,
        account_id,
        clock=clock,
        name=payload.name,
        account_type=payload.type,
        opening_balance_cents=payload.opening_balance_cents if "opening_balance_cents" in payload.model_fields_set else None,
        opening_balance_date=payload.opening_balance_date if "opening_balance_date" in payload.model_fields_set else None,
        is_active=payload.is_active if "is_active" in payload.model_fields_set else None,
    )
    as_of, rows = ledger.list_accounts(session, clock)
    balance = next(item_balance for item, item_balance in rows if item.id == account.id)
    return _account_response(account, balance, as_of)


@router.delete("/accounts/{account_id}", status_code=204)
def remove_account(account_id: str, session: Session = Depends(get_session)) -> Response:
    ledger.delete_account(session, account_id)
    return Response(status_code=204)


@router.get("/categories", response_model=CategoryListResponse)
def read_categories(
    direction: str | None = None,
    session: Session = Depends(get_session),
) -> CategoryListResponse:
    categories = ledger.list_categories(session, direction)
    return CategoryListResponse(
        items=[CategoryResponse.model_validate(category, from_attributes=True) for category in categories]
    )


@router.post("/categories", response_model=CategoryResponse, status_code=201)
def create_category(payload: CategoryCreate, session: Session = Depends(get_session)) -> CategoryResponse:
    category = ledger.create_category(session, name=payload.name, direction=payload.direction)
    return CategoryResponse.model_validate(category, from_attributes=True)


@router.get("/transactions", response_model=TransactionListResponse)
def read_transactions(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    start_date: date | None = None,
    end_date: date | None = None,
    account_id: str | None = None,
    category_id: str | None = None,
    kind: str | None = None,
    q: str | None = None,
    sort: str = "transacted_on",
    direction: str = "desc",
    session: Session = Depends(get_session),
) -> TransactionListResponse:
    items, total = ledger.list_transactions(
        session,
        page=page,
        page_size=page_size,
        start_date=start_date,
        end_date=end_date,
        account_id=account_id,
        category_id=category_id,
        kind=kind,
        query=q,
        sort=sort,
        direction=direction,
    )
    return TransactionListResponse(
        items=[_transaction_response(item) for item in items],
        page=page,
        page_size=page_size,
        total=total,
    )


@router.post("/transactions", response_model=TransactionResponse, status_code=201)
def create_transaction(
    payload: TransactionCreate,
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> TransactionResponse:
    transaction = ledger.create_transaction(
        session,
        clock=clock,
        account_id=payload.account_id,
        transacted_on=payload.transacted_on,
        kind=payload.kind,
        amount_cents=payload.amount_cents,
        description=payload.description,
        merchant=payload.merchant,
        category_id=payload.category_id,
        original_transaction_id=payload.original_transaction_id,
    )
    return _transaction_response(transaction)


@router.get("/transactions/{transaction_id}", response_model=TransactionResponse)
def read_transaction(transaction_id: str, session: Session = Depends(get_session)) -> TransactionResponse:
    return _transaction_response(ledger.get_transaction(session, transaction_id))


@router.patch("/transactions/{transaction_id}", response_model=TransactionResponse)
def update_transaction(
    transaction_id: str,
    payload: TransactionUpdate,
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> TransactionResponse:
    transaction = ledger.update_transaction(
        session,
        transaction_id,
        clock=clock,
        transacted_on=payload.transacted_on if "transacted_on" in payload.model_fields_set else None,
        amount_cents=payload.amount_cents if "amount_cents" in payload.model_fields_set else None,
        description=payload.description if "description" in payload.model_fields_set else None,
        merchant=payload.merchant,
        merchant_set="merchant" in payload.model_fields_set,
        category_id=payload.category_id if "category_id" in payload.model_fields_set else None,
    )
    return _transaction_response(transaction)


@router.delete("/transactions/{transaction_id}", status_code=204)
def remove_transaction(transaction_id: str, session: Session = Depends(get_session)) -> Response:
    ledger.delete_transaction(session, transaction_id)
    return Response(status_code=204)


@router.post("/transfers", response_model=TransferResponse, status_code=201)
def create_transfer(
    payload: TransferCreate,
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> TransferResponse:
    legs = ledger.create_transfer(
        session,
        clock=clock,
        from_account_id=payload.from_account_id,
        to_account_id=payload.to_account_id,
        transacted_on=payload.transacted_on,
        amount_cents=payload.amount_cents,
        description=payload.description,
    )
    return _transfer_response(legs)


@router.get("/transfers/{group_id}", response_model=TransferResponse)
def read_transfer(group_id: str, session: Session = Depends(get_session)) -> TransferResponse:
    return _transfer_response(ledger.get_transfer(session, group_id))


@router.patch("/transfers/{group_id}", response_model=TransferResponse)
def update_transfer(
    group_id: str,
    payload: TransferUpdate,
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> TransferResponse:
    legs = ledger.update_transfer(
        session,
        group_id,
        clock=clock,
        transacted_on=payload.transacted_on if "transacted_on" in payload.model_fields_set else None,
        amount_cents=payload.amount_cents if "amount_cents" in payload.model_fields_set else None,
        description=payload.description if "description" in payload.model_fields_set else None,
    )
    return _transfer_response(legs)


@router.delete("/transfers/{group_id}", status_code=204)
def remove_transfer(group_id: str, session: Session = Depends(get_session)) -> Response:
    ledger.delete_transfer(session, group_id)
    return Response(status_code=204)
