from uuid import uuid4

from fastapi import APIRouter, Query

from app.agent.factory import current_provider
from app.agent.orchestrator import not_configured_result, run_turn
from app.agent.registry import ExecutedTool, execute_tool
from app.agent.store import (
    add_user_message,
    create_session,
    list_messages,
    list_sessions,
    load_history,
    message_schema,
    read_scope,
    read_trace,
    require_session,
    save_turn,
    session_schema,
    turn_response,
    write_scope,
)
from app.core.clock import get_clock
from app.core.config import get_settings
from app.core.database import get_session_factory
from app.core.errors import AppError
from app.schemas.agent import (
    AgentStatus,
    ChatRequest,
    ChatResponse,
    MessageListResponse,
    SessionCreate,
    SessionListResponse,
    SessionSummary,
    TraceResponse,
)

router = APIRouter()


@router.post("/agent/sessions", response_model=SessionSummary, status_code=201)
def post_session(payload: SessionCreate) -> SessionSummary:
    with write_scope() as session:
        row = create_session(session, get_clock(), payload.title)
        return session_schema(row)


@router.get("/agent/sessions", response_model=SessionListResponse)
def get_sessions(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> SessionListResponse:
    with read_scope() as session:
        rows, total = list_sessions(session, page=page, page_size=page_size)
        return SessionListResponse(
            items=[session_schema(row) for row in rows],
            page=page,
            page_size=page_size,
            total=total,
        )


@router.get("/agent/sessions/{session_id}/messages", response_model=MessageListResponse)
def get_messages(
    session_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
) -> MessageListResponse:
    with read_scope() as session:
        rows, total = list_messages(session, session_id, page=page, page_size=page_size)
        return MessageListResponse(
            items=[message_schema(row) for row in rows],
            page=page,
            page_size=page_size,
            total=total,
        )


@router.post("/agent/chat", response_model=ChatResponse)
def post_chat(payload: ChatRequest) -> ChatResponse:
    settings = get_settings()
    clock = get_clock()
    with write_scope() as session:
        record = require_session(session, payload.session_id)
        user_message = add_user_message(session, record, payload.message, clock)
        history = load_history(session, record.id, user_message.id)
        session_id = record.id
        user_text = user_message.content
    trace_id = str(uuid4())
    provider = current_provider()
    if provider is None:
        result = not_configured_result(
            provider_name=settings.llm_provider,
            model=settings.llm_model,
            started_at=clock.now_utc(),
        )
        with write_scope() as session:
            save_turn(session, session_id, trace_id, result, clock)
        raise AppError(
            "PROVIDER_UNAVAILABLE",
            result.reply,
            503,
            {"trace_id": trace_id, "availability": "not_configured", "reason": result.error_code},
        )

    def runner(name: str, arguments: str, evidence_start: int) -> ExecutedTool:
        tool_session = get_session_factory()()
        try:
            return execute_tool(
                name,
                arguments,
                session=tool_session,
                clock=clock,
                provider_tool_call_id="",
                evidence_start=evidence_start,
            )
        finally:
            tool_session.rollback()
            tool_session.close()

    result = run_turn(
        provider=provider,
        runner=runner,
        clock=clock,
        history=history,
        user_message=user_text,
        provider_name=settings.llm_provider.strip().lower() or "deepseek",
        model=settings.llm_model.strip(),
        thinking_enabled=settings.thinking_enabled,
        timeout_seconds=float(settings.llm_timeout_seconds),
        max_retries=settings.llm_max_retries,
    )
    with write_scope() as session:
        save_turn(session, session_id, trace_id, result, clock)
    if result.provider_failed:
        raise AppError(
            "PROVIDER_UNAVAILABLE",
            result.reply,
            503,
            {"trace_id": trace_id, "availability": settings.llm_availability(), "reason": result.error_code},
        )
    return turn_response(session_id, trace_id, result)


@router.get("/agent/status", response_model=AgentStatus)
def get_status() -> AgentStatus:
    settings = get_settings()
    return AgentStatus(
        provider=settings.llm_provider,
        model=settings.llm_model,
        thinking=settings.llm_thinking,
        availability=settings.llm_availability(),
        credentials_present=bool(settings.llm_api_key.strip()),
    )


@router.get("/agent/traces/{trace_id}", response_model=TraceResponse)
def get_trace(trace_id: str) -> TraceResponse:
    with read_scope() as session:
        return read_trace(session, trace_id)
