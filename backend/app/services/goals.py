from dataclasses import dataclass
from datetime import date
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.clock import Clock
from app.core.errors import AppError
from app.models.planning import GoalAllocation, SavingsGoal
from app.schemas.planning import AllocationCreate, GoalCreate, GoalUpdate
from app.services.seed import DEFAULT_USER_ID
from app.utils.dates import add_months, remaining_months
from app.utils.money import ceil_div, ensure_aggregate, usage_percent_text


@dataclass(frozen=True)
class GoalProgress:
    as_of: date
    remaining_months: int
    overdue: bool
    state: str
    allocated_cents: int
    remaining_cents: int
    completion_percent: str
    required_per_month_cents: int | None


def _guard(value: int) -> int:
    try:
        return ensure_aggregate(value)
    except OverflowError as exc:
        raise AppError("VALIDATION_ERROR", "Amount exceeds the supported range", 400) from exc


def _clean_name(value: str) -> str:
    text = value.strip()
    if not text or len(text) > 100:
        raise AppError("VALIDATION_ERROR", "Name must be 1-100 characters", 400)
    return text


def _clean_note(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    if len(text) > 200:
        raise AppError("VALIDATION_ERROR", "Note must be at most 200 characters", 400)
    return text


def _validate_deadline(created_on: date, deadline_on: date) -> None:
    latest = add_months(created_on, 36)
    if not created_on < deadline_on <= latest:
        raise AppError(
            "VALIDATION_ERROR",
            "Deadline must be after the creation date and within 36 months",
            400,
        )


def _resolve_schedule(created_on: date, duration_months: int | None, deadline_on: date | None) -> tuple[int, date]:
    if duration_months is None and deadline_on is None:
        raise AppError("VALIDATION_ERROR", "Provide a duration or a deadline", 400)
    if duration_months is not None and not 1 <= duration_months <= 36:
        raise AppError("VALIDATION_ERROR", "Duration must be from 1 to 36 months", 400)
    if duration_months is not None and deadline_on is not None:
        if deadline_on != add_months(created_on, duration_months):
            raise AppError("VALIDATION_ERROR", "Deadline does not match the requested duration", 400)
        _validate_deadline(created_on, deadline_on)
        return duration_months, deadline_on
    if duration_months is not None:
        deadline = add_months(created_on, duration_months)
        _validate_deadline(created_on, deadline)
        return duration_months, deadline
    assert deadline_on is not None
    _validate_deadline(created_on, deadline_on)
    duration = remaining_months(created_on, deadline_on)
    if not 1 <= duration <= 36:
        raise AppError("VALIDATION_ERROR", "Deadline must be within 1 to 36 months", 400)
    return duration, deadline_on


def require_goal(session: Session, goal_id: str) -> SavingsGoal:
    goal = session.get(SavingsGoal, goal_id)
    if goal is None or goal.user_id != DEFAULT_USER_ID:
        raise AppError("NOT_FOUND", "Savings goal was not found", 404)
    return goal


def list_goal_rows(session: Session) -> list[SavingsGoal]:
    return list(
        session.scalars(
            select(SavingsGoal)
            .where(SavingsGoal.user_id == DEFAULT_USER_ID)
            .order_by(SavingsGoal.deadline_on, SavingsGoal.name, SavingsGoal.id)
        ).all()
    )


def allocated_amount(session: Session, goal: SavingsGoal) -> int:
    delta_sum = int(
        session.scalar(
            select(func.coalesce(func.sum(GoalAllocation.delta_cents), 0)).where(GoalAllocation.goal_id == goal.id)
        )
        or 0
    )
    return _guard(goal.initial_allocated_cents + delta_sum)


def measure_goal(goal: SavingsGoal, allocated: int, as_of: date) -> GoalProgress:
    allocated_cents = _guard(allocated)
    remaining_cents = max(0, _guard(goal.target_cents - allocated_cents))
    months_left = remaining_months(as_of, goal.deadline_on)
    if goal.status == "archived":
        state = "archived"
        overdue = False
        required = None
    elif remaining_cents == 0:
        state = "completed"
        overdue = False
        required = 0
    elif goal.deadline_on <= as_of:
        state = "overdue"
        overdue = True
        required = None
    else:
        state = "active"
        overdue = False
        required = ceil_div(remaining_cents, months_left)
    return GoalProgress(
        as_of=as_of,
        remaining_months=months_left,
        overdue=overdue,
        state=state,
        allocated_cents=allocated_cents,
        remaining_cents=remaining_cents,
        completion_percent=usage_percent_text(allocated_cents, goal.target_cents),
        required_per_month_cents=required,
    )


def sync_stored_status(goal: SavingsGoal, allocated: int) -> None:
    if goal.status == "archived":
        return
    goal.status = "completed" if allocated >= goal.target_cents else "active"


def allocation_history(session: Session, goal: SavingsGoal) -> list[dict[str, object]]:
    rows = session.scalars(
        select(GoalAllocation)
        .where(GoalAllocation.goal_id == goal.id)
        .order_by(GoalAllocation.allocated_on, GoalAllocation.created_at, GoalAllocation.id)
    ).all()
    history: list[dict[str, object]] = [
        {
            "id": None,
            "source": "initial",
            "allocated_on": goal.created_on,
            "delta_cents": goal.initial_allocated_cents,
            "note": None,
            "created_at": goal.created_at,
        }
    ]
    for row in rows:
        history.append(
            {
                "id": row.id,
                "source": "adjustment",
                "allocated_on": row.allocated_on,
                "delta_cents": row.delta_cents,
                "note": row.note,
                "created_at": row.created_at,
            }
        )
    return history


def goal_payload(
    session: Session,
    goal: SavingsGoal,
    as_of: date,
    *,
    feasible_alone: bool | None = None,
    with_history: bool = False,
) -> dict[str, object]:
    progress = measure_goal(goal, allocated_amount(session, goal), as_of)
    payload: dict[str, object] = {
        "id": goal.id,
        "name": goal.name,
        "target_cents": goal.target_cents,
        "initial_allocated_cents": goal.initial_allocated_cents,
        "duration_months": goal.duration_months,
        "created_on": goal.created_on,
        "deadline_on": goal.deadline_on,
        "stored_status": goal.status,
        "as_of": progress.as_of,
        "remaining_months": progress.remaining_months,
        "overdue": progress.overdue,
        "state": progress.state,
        "allocated_cents": progress.allocated_cents,
        "remaining_cents": progress.remaining_cents,
        "completion_percent": progress.completion_percent,
        "required_per_month_cents": progress.required_per_month_cents,
        "feasible_alone": feasible_alone,
    }
    if with_history:
        payload["allocations"] = allocation_history(session, goal)
    return payload


def active_goal_summaries(session: Session, clock: Clock) -> list[dict[str, object]]:
    as_of = clock.today_hk()
    summaries: list[dict[str, object]] = []
    for goal in list_goal_rows(session):
        if goal.status == "archived":
            continue
        progress = measure_goal(goal, allocated_amount(session, goal), as_of)
        summaries.append(
            {
                "id": goal.id,
                "name": goal.name,
                "state": progress.state,
                "deadline_on": goal.deadline_on,
                "target_cents": goal.target_cents,
                "allocated_cents": progress.allocated_cents,
                "remaining_cents": progress.remaining_cents,
                "completion_percent": progress.completion_percent,
                "required_per_month_cents": progress.required_per_month_cents,
            }
        )
    return summaries


def create_goal(session: Session, clock: Clock, payload: GoalCreate) -> dict[str, object]:
    created_on = clock.today_hk()
    duration, deadline = _resolve_schedule(created_on, payload.duration_months, payload.deadline_on)
    now = clock.now_utc()
    goal = SavingsGoal(
        id=str(uuid4()),
        user_id=DEFAULT_USER_ID,
        name=_clean_name(payload.name),
        target_cents=payload.target_cents,
        initial_allocated_cents=payload.initial_allocated_cents,
        duration_months=duration,
        deadline_on=deadline,
        status="completed" if payload.initial_allocated_cents >= payload.target_cents else "active",
        created_on=created_on,
        created_at=now,
        updated_at=now,
    )
    session.add(goal)
    session.flush()
    return goal_payload(session, goal, created_on, with_history=True)


def update_goal(session: Session, clock: Clock, goal_id: str, payload: GoalUpdate) -> dict[str, object]:
    goal = require_goal(session, goal_id)
    reactivating = goal.status == "archived" and payload.status == "active"
    if goal.status == "archived" and not reactivating:
        raise AppError("VALIDATION_ERROR", "Archived goals can only be reactivated", 400)
    if payload.status == "archived" and (
        payload.name is not None or payload.target_cents is not None or payload.deadline_on is not None
    ):
        raise AppError("VALIDATION_ERROR", "Archive a goal without changing its other fields", 400)
    if payload.name is not None:
        goal.name = _clean_name(payload.name)
    if payload.target_cents is not None:
        goal.target_cents = payload.target_cents
    if payload.deadline_on is not None:
        _validate_deadline(goal.created_on, payload.deadline_on)
        goal.deadline_on = payload.deadline_on
    if payload.status == "archived":
        goal.status = "archived"
    else:
        if reactivating:
            goal.status = "active"
        sync_stored_status(goal, allocated_amount(session, goal))
    goal.updated_at = clock.now_utc()
    session.flush()
    return goal_payload(session, goal, clock.today_hk(), with_history=True)


def add_allocation(session: Session, clock: Clock, goal_id: str, payload: AllocationCreate) -> dict[str, object]:
    goal = require_goal(session, goal_id)
    if goal.status == "archived":
        raise AppError("VALIDATION_ERROR", "Archived goals cannot receive allocations", 400)
    today = clock.today_hk()
    if payload.allocated_on < goal.created_on:
        raise AppError("VALIDATION_ERROR", "Allocation date cannot be before the goal was created", 400)
    if payload.allocated_on > today:
        raise AppError("VALIDATION_ERROR", "Allocation date cannot be in the future", 400)
    proposed = allocated_amount(session, goal) + payload.delta_cents
    proposed = _guard(proposed)
    if proposed < 0:
        raise AppError(
            "VALIDATION_ERROR",
            "Allocated amount cannot become negative",
            400,
            {"allocated_cents": proposed},
        )
    now = clock.now_utc()
    row = GoalAllocation(
        id=str(uuid4()),
        goal_id=goal.id,
        allocated_on=payload.allocated_on,
        delta_cents=payload.delta_cents,
        note=_clean_note(payload.note),
        created_at=now,
    )
    session.add(row)
    sync_stored_status(goal, proposed)
    goal.updated_at = now
    session.flush()
    return {
        "goal": goal_payload(session, goal, today, with_history=True),
        "allocation": {
            "id": row.id,
            "source": "adjustment",
            "allocated_on": row.allocated_on,
            "delta_cents": row.delta_cents,
            "note": row.note,
            "created_at": row.created_at,
        },
    }


def goal_detail(session: Session, clock: Clock, goal_id: str) -> dict[str, object]:
    goal = require_goal(session, goal_id)
    return goal_payload(session, goal, clock.today_hk(), with_history=True)
