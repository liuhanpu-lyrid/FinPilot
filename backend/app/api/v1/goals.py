from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.clock import Clock, get_clock
from app.core.database import get_session
from app.schemas.planning import (
    AllocationCreate,
    AllocationResult,
    GoalCreate,
    GoalDetail,
    GoalListResponse,
    GoalUpdate,
    SimulationRequest,
    SimulationResponse,
)
from app.services.goals import add_allocation, create_goal, goal_detail, update_goal
from app.services.planning import goal_collection, simulate_savings

router = APIRouter()


@router.post("/goals/simulate", response_model=SimulationResponse)
def simulate_goal(
    payload: SimulationRequest,
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> SimulationResponse:
    return SimulationResponse.model_validate(simulate_savings(session, clock, payload))


@router.get("/goals", response_model=GoalListResponse)
def read_goals(
    include_archived: bool = False,
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> GoalListResponse:
    return GoalListResponse.model_validate(goal_collection(session, clock, include_archived=include_archived))


@router.post("/goals", response_model=GoalDetail, status_code=201)
def post_goal(
    payload: GoalCreate,
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> GoalDetail:
    return GoalDetail.model_validate(create_goal(session, clock, payload))


@router.get("/goals/{goal_id}", response_model=GoalDetail)
def read_goal(
    goal_id: str,
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> GoalDetail:
    return GoalDetail.model_validate(goal_detail(session, clock, goal_id))


@router.patch("/goals/{goal_id}", response_model=GoalDetail)
def patch_goal(
    goal_id: str,
    payload: GoalUpdate,
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> GoalDetail:
    return GoalDetail.model_validate(update_goal(session, clock, goal_id, payload))


@router.post("/goals/{goal_id}/allocations", response_model=AllocationResult)
def post_allocation(
    goal_id: str,
    payload: AllocationCreate,
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> AllocationResult:
    return AllocationResult.model_validate(add_allocation(session, clock, goal_id, payload))
