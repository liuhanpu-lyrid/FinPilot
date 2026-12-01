from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.core.clock import Clock, get_clock
from app.core.database import get_session
from app.schemas.analytics import BudgetItem, BudgetListResponse, BudgetUpsert
from app.services.budgets import delete_budget, list_budgets, upsert_budget

router = APIRouter()


def _item(payload: dict[str, object]) -> BudgetItem:
    return BudgetItem.model_validate(payload)


@router.get("/budgets", response_model=BudgetListResponse)
def read_budgets(month: str, session: Session = Depends(get_session)) -> BudgetListResponse:
    return BudgetListResponse(month=month, items=[_item(item) for item in list_budgets(session, month)])


@router.put("/budgets/{month}/{category_id}", response_model=BudgetItem)
def put_budget(
    month: str,
    category_id: str,
    payload: BudgetUpsert,
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> BudgetItem:
    return _item(
        upsert_budget(
            session,
            clock=clock,
            month=month,
            category_id=category_id,
            limit_cents=payload.limit_cents,
        )
    )


@router.delete("/budgets/{month}/{category_id}", status_code=204)
def remove_budget(month: str, category_id: str, session: Session = Depends(get_session)) -> Response:
    delete_budget(session, month, category_id)
    return Response(status_code=204)
