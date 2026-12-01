from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.classification.rules import create_rule, delete_rule, list_rules, update_rule
from app.core.clock import Clock, get_clock
from app.core.database import get_session
from app.schemas.imports import RuleCreateRequest, RuleResponse, RuleUpdateRequest

router = APIRouter()


def _response(rule: object) -> RuleResponse:
    return RuleResponse.model_validate(rule, from_attributes=True)


@router.get("/merchant-rules", response_model=list[RuleResponse])
def read_rules(session: Session = Depends(get_session)) -> list[RuleResponse]:
    return [_response(rule) for rule in list_rules(session)]


@router.post("/merchant-rules", response_model=RuleResponse, status_code=201)
def add_rule(
    payload: RuleCreateRequest,
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> RuleResponse:
    rule = create_rule(
        session,
        pattern=payload.merchant_pattern,
        category_id=payload.category_id,
        priority=payload.priority,
        created_at=clock.now_utc(),
    )
    return _response(rule)


@router.patch("/merchant-rules/{rule_id}", response_model=RuleResponse)
def patch_rule(
    rule_id: str,
    payload: RuleUpdateRequest,
    session: Session = Depends(get_session),
) -> RuleResponse:
    rule = update_rule(
        session,
        rule_id,
        pattern=payload.merchant_pattern,
        category_id=payload.category_id,
        priority=payload.priority,
        is_active=payload.is_active,
    )
    return _response(rule)


@router.delete("/merchant-rules/{rule_id}", status_code=204)
def remove_rule(rule_id: str, session: Session = Depends(get_session)) -> Response:
    delete_rule(session, rule_id)
    return Response(status_code=204)
