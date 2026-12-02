import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.agent.orchestrator import HistoryMessage, TurnResult
from app.agent.prompts import prior_evidence_note
from app.core.clock import Clock
from app.core.config import get_settings
from app.core.logging import redact_text
from app.core.database import get_session_factory
from app.core.errors import AppError
from app.models.agent import AgentMessage, AgentRun, AgentSession, AgentToolCall
from app.schemas.agent import (
    AgentMessage as AgentMessageSchema,
    ChatResponse,
    SessionSummary,
    TraceResponse,
    TraceToolCall,
)
from app.services.seed import DEFAULT_USER_ID

MAX_SESSIONS = 50
MAX_MESSAGES = 200
DEFAULT_TITLE = "New conversation"


@contextmanager
def write_scope() -> Iterator[Session]:
    session = get_session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@contextmanager
def read_scope() -> Iterator[Session]:
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def _next_timestamp(session: Session, session_id: str, clock: Clock) -> datetime:
    now = clock.now_utc()
    latest_value = session.scalar(select(func.max(AgentMessage.created_at)).where(AgentMessage.session_id == session_id))
    latest: datetime | None
    if isinstance(latest_value, datetime):
        latest = latest_value
    elif isinstance(latest_value, str):
        latest = datetime.fromisoformat(latest_value)
    else:
        latest = None
    if latest is not None:
        if latest.tzinfo is None:
            latest = latest.replace(tzinfo=timezone.utc)
        if now <= latest:
            return latest + timedelta(microseconds=1)
    return now


def create_session(session: Session, clock: Clock, title: str | None) -> AgentSession:
    now = clock.now_utc()
    row = AgentSession(
        id=str(uuid4()),
        user_id=DEFAULT_USER_ID,
        title=(title or DEFAULT_TITLE)[:80],
        created_at=now,
        updated_at=now,
    )
    session.add(row)
    session.flush()
    _prune_sessions(session)
    return row


def list_sessions(session: Session, *, page: int, page_size: int) -> tuple[list[AgentSession], int]:
    base = select(AgentSession).where(AgentSession.user_id == DEFAULT_USER_ID)
    total = int(session.scalar(select(func.count()).select_from(base.subquery())) or 0)
    rows = session.scalars(
        base.order_by(AgentSession.updated_at.desc(), AgentSession.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return list(rows), total


def require_session(session: Session, session_id: str) -> AgentSession:
    row = session.get(AgentSession, session_id)
    if row is None or row.user_id != DEFAULT_USER_ID:
        raise AppError("NOT_FOUND", "Agent session was not found", 404)
    return row


def list_messages(session: Session, session_id: str, *, page: int, page_size: int) -> tuple[list[AgentMessage], int]:
    require_session(session, session_id)
    base = select(AgentMessage).where(AgentMessage.session_id == session_id)
    total = int(session.scalar(select(func.count()).select_from(base.subquery())) or 0)
    rows = session.scalars(
        base.order_by(AgentMessage.created_at.asc(), AgentMessage.id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return list(rows), total


def add_user_message(session: Session, row: AgentSession, content: str, clock: Clock) -> AgentMessage:
    now = _next_timestamp(session, row.id, clock)
    prior_user = session.scalar(
        select(func.count()).select_from(AgentMessage).where(
            AgentMessage.session_id == row.id,
            AgentMessage.role == "user",
        )
    )
    if row.title == DEFAULT_TITLE and int(prior_user or 0) == 0:
        row.title = content[:80]
    message = AgentMessage(
        id=str(uuid4()),
        session_id=row.id,
        role="user",
        content=content,
        status="received",
        reply_json=None,
        created_at=now,
    )
    row.updated_at = now
    session.add(message)
    session.flush()
    _trim_messages(session, row.id)
    return message


def load_history(session: Session, session_id: str, exclude_message_id: str) -> list[HistoryMessage]:
    rows = session.scalars(
        select(AgentMessage)
        .where(AgentMessage.session_id == session_id, AgentMessage.id != exclude_message_id)
        .order_by(AgentMessage.created_at.desc(), AgentMessage.id.desc())
        .limit(12)
    ).all()
    return [HistoryMessage(role=row.role, content=_history_content(row)) for row in reversed(rows)]


def _history_content(row: AgentMessage) -> str:
    if row.role != "assistant" or not row.reply_json:
        return row.content
    try:
        payload = json.loads(row.reply_json)
    except json.JSONDecodeError:
        return row.content
    evidence = payload.get("evidence") if isinstance(payload, dict) else None
    if not isinstance(evidence, list):
        return row.content
    note = prior_evidence_note(evidence)
    if not note:
        return row.content
    return f"{row.content}\n\n{note}"


def save_turn(session: Session, session_id: str, trace_id: str, result: TurnResult, clock: Clock) -> AgentMessage:
    now = _next_timestamp(session, session_id, clock)
    row = require_session(session, session_id)
    response = turn_response(session_id, trace_id, result)
    message = AgentMessage(
        id=str(uuid4()),
        session_id=session_id,
        role="assistant",
        content=response.reply,
        status=response.status,
        reply_json=response.model_dump_json(),
        created_at=now,
    )
    session.add(message)
    usage = result.usage
    cost = result.cost
    session.add(
        AgentRun(
            trace_id=trace_id,
            session_id=session_id,
            message_id=message.id,
            provider=result.provider_name or "deepseek",
            model=(result.model or "")[:80],
            status=response.status,
            provider_request_count=result.provider_request_count,
            tool_round_count=result.tool_round_count,
            tool_call_count=result.tool_call_count,
            started_at=result.started_at or now,
            finished_at=result.finished_at or now,
            duration_ms=result.duration_ms,
            prompt_tokens=usage.prompt_tokens if usage.responses else None,
            completion_tokens=usage.completion_tokens if usage.responses else None,
            total_tokens=usage.total_tokens if usage.responses else None,
            cached_tokens=usage.cached_for_estimate,
            estimated_cost_usd=None if cost is None else cost.estimated_cost_usd,
            estimated_cost_usd_upper=None if cost is None else cost.estimated_cost_usd_upper,
            estimated_cost_basis=None if cost is None else cost.estimated_cost_basis,
            billed_cost_usd=None,
            error_code=result.error_code,
        )
    )
    for execution in result.executions:
        session.add(
            AgentToolCall(
                id=str(uuid4()),
                trace_id=trace_id,
                provider_tool_call_id=execution.provider_tool_call_id[:80],
                tool_name=execution.name[:64],
                arguments_json=json.dumps(execution.arguments, separators=(",", ":"), default=str),
                result_summary_json=json.dumps(execution.audit, separators=(",", ":"), default=str),
                status=execution.status,
                duration_ms=execution.duration_ms,
                created_at=now,
            )
        )
    row.updated_at = now
    session.flush()
    _trim_messages(session, session_id)
    return message


def turn_response(session_id: str, trace_id: str, result: TurnResult) -> ChatResponse:
    kinds = {"clarification", "explanation", "ledger", "historical_estimate", "simulation"}
    statuses = {"completed", "tool_limit", "provider_unavailable"}
    confidences = {"actual", "low", "medium", "insufficient", "not_applicable"}
    grounding = result.grounding_status if result.grounding_status in {"grounded", "fallback", "unavailable"} else "unavailable"
    return ChatResponse(
        session_id=session_id,
        reply=result.reply,
        grounding_status=grounding,  # type: ignore[arg-type]
        answer_kind=result.answer_kind if result.answer_kind in kinds else "explanation",  # type: ignore[arg-type]
        evidence=result.evidence,
        used_tools=result.used_tools,
        data_periods=result.data_periods,
        data_period=result.data_period,
        confidence=result.confidence if result.confidence in confidences else "not_applicable",  # type: ignore[arg-type]
        assumptions=result.assumptions,
        warnings=result.warnings,
        trace_id=trace_id,
        status=result.status if result.status in statuses else "completed",  # type: ignore[arg-type]
        fallback_reason=result.fallback_reason,
        model_reply=_captured_model_reply(result.model_reply),
    )


def _captured_model_reply(content: str | None) -> str | None:
    if not content or get_settings().env != "test" or os.environ.get("FINPILOT_EVAL_CAPTURE") != "1":
        return None
    return redact_text(content)


def message_schema(row: AgentMessage) -> AgentMessageSchema:
    reply = None
    if row.reply_json:
        try:
            reply = ChatResponse.model_validate_json(row.reply_json)
        except ValueError:
            reply = None
    role = row.role if row.role in {"user", "assistant"} else "assistant"
    return AgentMessageSchema(
        id=row.id,
        role=role,  # type: ignore[arg-type]
        content=row.content,
        status=row.status,
        created_at=row.created_at,
        reply=reply,
    )


def session_schema(row: AgentSession) -> SessionSummary:
    return SessionSummary(id=row.id, title=row.title, created_at=row.created_at, updated_at=row.updated_at)


def read_trace(session: Session, trace_id: str) -> TraceResponse:
    run = session.get(AgentRun, trace_id)
    if run is None:
        raise AppError("NOT_FOUND", "Agent trace was not found", 404)
    require_session(session, run.session_id)
    calls = session.scalars(
        select(AgentToolCall).where(AgentToolCall.trace_id == trace_id).order_by(AgentToolCall.created_at, AgentToolCall.id)
    ).all()
    return TraceResponse(
        trace_id=run.trace_id,
        provider=run.provider,
        model=run.model,
        status=run.status,
        duration_ms=run.duration_ms,
        provider_request_count=run.provider_request_count,
        tool_round_count=run.tool_round_count,
        tool_call_count=run.tool_call_count,
        prompt_tokens=run.prompt_tokens,
        completion_tokens=run.completion_tokens,
        total_tokens=run.total_tokens,
        cached_tokens=run.cached_tokens,
        estimated_cost_usd=run.estimated_cost_usd,
        estimated_cost_usd_upper=run.estimated_cost_usd_upper,
        estimated_cost_basis=run.estimated_cost_basis,
        billed_cost_usd=None,
        tool_calls=[
            TraceToolCall(
                tool_name=call.tool_name,
                status=call.status,
                duration_ms=call.duration_ms,
                argument_keys=_argument_keys(call.arguments_json),
                result_summary=_summary(call.result_summary_json),
            )
            for call in calls
        ],
    )


def _argument_keys(raw: str) -> list[str]:
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(payload, dict):
        return []
    return sorted(str(key) for key in payload)


def _summary(raw: str) -> dict[str, object]:
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    if not isinstance(payload, dict):
        return {}
    return {str(key): value for key, value in payload.items()}


def _prune_sessions(session: Session) -> None:
    total = int(
        session.scalar(select(func.count()).select_from(AgentSession).where(AgentSession.user_id == DEFAULT_USER_ID)) or 0
    )
    excess = total - MAX_SESSIONS
    if excess <= 0:
        return
    old_ids = session.scalars(
        select(AgentSession.id)
        .where(AgentSession.user_id == DEFAULT_USER_ID)
        .order_by(AgentSession.updated_at.asc(), AgentSession.id.asc())
        .limit(excess)
    ).all()
    if old_ids:
        session.execute(delete(AgentSession).where(AgentSession.id.in_(old_ids)))
        session.flush()


def _trim_messages(session: Session, session_id: str) -> None:
    total = int(
        session.scalar(select(func.count()).select_from(AgentMessage).where(AgentMessage.session_id == session_id)) or 0
    )
    excess = total - MAX_MESSAGES
    if excess <= 0:
        return
    old_ids = list(
        session.scalars(
            select(AgentMessage.id)
            .where(AgentMessage.session_id == session_id)
            .order_by(AgentMessage.created_at.asc(), AgentMessage.id.asc())
            .limit(excess)
        ).all()
    )
    if not old_ids:
        return
    run_ids = list(
        session.scalars(select(AgentRun.trace_id).where(AgentRun.message_id.in_(old_ids))).all()
    )
    if run_ids:
        session.execute(delete(AgentToolCall).where(AgentToolCall.trace_id.in_(run_ids)))
        session.execute(delete(AgentRun).where(AgentRun.trace_id.in_(run_ids)))
    session.execute(delete(AgentMessage).where(AgentMessage.id.in_(old_ids)))
    session.flush()
