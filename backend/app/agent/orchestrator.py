import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.agent.dates import allowed_context_dates
from app.agent.grounding import GroundedAnswer, extract_model_answer, ground_answer
from app.agent.pricing import CostEstimate, estimate_cost
from app.agent.prompts import build_system_prompt, final_instruction, limit_instruction
from app.agent.provider import ChatMessage, LlmProvider, ProviderError, ProviderResponse, ToolCall, UsageTotals
from app.agent.registry import ExecutedTool, tool_definitions
from app.core.clock import Clock
from app.schemas.agent import DataPeriodOut, EvidenceItem, PrimaryPeriod

MAX_PROVIDER_REQUESTS = 4
MAX_TOOL_ROUNDS = 3
MAX_TOOL_CALLS = 6
MAX_HISTORY_MESSAGES = 12
HISTORY_CHAR_BUDGET = 24_000
OVERALL_DEADLINE_SECONDS = 90

NOT_CONFIGURED = (
    "The financial model is not configured. Add the API key on the server. Other finance features remain available."
)

ToolRunner = Callable[[str, str, int], ExecutedTool]


@dataclass
class HistoryMessage:
    role: str
    content: str


@dataclass
class TurnResult:
    reply: str
    grounding_status: str
    answer_kind: str
    evidence: list[EvidenceItem]
    used_tools: list[str]
    confidence: str
    assumptions: list[str]
    warnings: list[str]
    data_periods: list[DataPeriodOut]
    data_period: PrimaryPeriod | None
    status: str
    provider_failed: bool
    error_code: str | None
    provider_request_count: int
    tool_round_count: int
    tool_call_count: int
    executions: list[ExecutedTool] = field(default_factory=list)
    usage: UsageTotals = field(default_factory=UsageTotals)
    cost: CostEstimate | None = None
    model: str = ""
    provider_name: str = ""
    started_at: datetime | None = None
    finished_at: datetime | None = None
    duration_ms: int = 0
    fallback_reason: str | None = None
    model_reply: str | None = None


class _Stop(Exception):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def not_configured_result(*, provider_name: str, model: str, started_at: datetime) -> TurnResult:
    return TurnResult(
        reply=NOT_CONFIGURED,
        grounding_status="unavailable",
        answer_kind="explanation",
        evidence=[],
        used_tools=[],
        confidence="not_applicable",
        assumptions=[],
        warnings=[],
        data_periods=[],
        data_period=None,
        status="provider_unavailable",
        provider_failed=True,
        error_code="NOT_CONFIGURED",
        provider_request_count=0,
        tool_round_count=0,
        tool_call_count=0,
        model=model,
        provider_name=provider_name,
        started_at=started_at,
        finished_at=started_at,
    )


def run_turn(
    *,
    provider: LlmProvider,
    runner: ToolRunner,
    clock: Clock,
    history: list[HistoryMessage],
    user_message: str,
    provider_name: str,
    model: str,
    thinking_enabled: bool,
    timeout_seconds: float,
    max_retries: int,
    grounding: str = "enforce",
) -> TurnResult:
    started_at = clock.now_utc()
    monotonic_start = time.monotonic()
    attempts = 0
    rounds = 0
    calls = 0
    evidence: list[EvidenceItem] = []
    executions: list[ExecutedTool] = []
    assumptions: list[str] = []
    warnings: list[str] = []
    usage = UsageTotals()
    seen_ids: set[str] = set()
    hit_limit = False
    messages = _messages(clock, history, user_message)
    catalog = tool_definitions()

    def deadline() -> bool:
        return time.monotonic() - monotonic_start > OVERALL_DEADLINE_SECONDS

    def request(next_tools: list[dict[str, Any]] | None) -> ProviderResponse:
        nonlocal attempts
        if attempts >= MAX_PROVIDER_REQUESTS or deadline():
            raise _Stop("TIMEOUT" if deadline() else "LIMIT")
        attempts += 1
        try:
            response = provider.complete(messages=messages, tools=next_tools, timeout_seconds=timeout_seconds)
        except ProviderError as exc:
            if not exc.retryable or max_retries < 1 or attempts >= MAX_PROVIDER_REQUESTS or deadline():
                raise
            attempts += 1
            response = provider.complete(messages=messages, tools=next_tools, timeout_seconds=timeout_seconds)
        usage.add(response.usage)
        return response

    try:
        response = request(catalog)
        while response.tool_calls:
            batch = _unique_calls(response.tool_calls, seen_ids)
            overflow = (
                rounds >= MAX_TOOL_ROUNDS
                or calls >= MAX_TOOL_CALLS
                or calls + len(batch) > MAX_TOOL_CALLS
                or attempts >= MAX_PROVIDER_REQUESTS
                or not batch
            )
            if overflow:
                hit_limit = True
                if attempts >= MAX_PROVIDER_REQUESTS or deadline():
                    return _from_evidence(
                        evidence, assumptions, warnings, executions, usage, started_at, clock,
                        attempts, rounds, calls, provider_name, model, monotonic_start, status="tool_limit",
                    )
                messages.append(ChatMessage(role="system", content=limit_instruction()))
                response = request(None)
                break
            tools_remain = attempts < MAX_PROVIDER_REQUESTS - 1 and rounds + 1 < MAX_TOOL_ROUNDS and calls + len(batch) < MAX_TOOL_CALLS
            messages.append(
                ChatMessage(
                    role="assistant",
                    content=response.content,
                    tool_calls=batch,
                    reasoning_content=response.reasoning_content if thinking_enabled and tools_remain else None,
                )
            )
            rounds += 1
            for call in batch:
                calls += 1
                started = time.perf_counter()
                executed = runner(call.name, call.arguments, len(evidence))
                executed.provider_tool_call_id = call.id
                executed.duration_ms = int((time.perf_counter() - started) * 1000)
                executions.append(executed)
                evidence.extend(executed.evidence)
                assumptions = _unique([*assumptions, *executed.assumptions])
                warnings = _unique([*warnings, *executed.warnings])
                messages.append(ChatMessage(role="tool", tool_call_id=call.id, content=executed.model_content))
            if attempts >= MAX_PROVIDER_REQUESTS or deadline():
                return _from_evidence(
                    evidence, assumptions, warnings, executions, usage, started_at, clock,
                    attempts, rounds, calls, provider_name, model, monotonic_start,
                    status="tool_limit" if hit_limit or calls >= MAX_TOOL_CALLS or rounds >= MAX_TOOL_ROUNDS else "completed",
                )
            if tools_remain:
                response = request(catalog)
            else:
                if calls >= MAX_TOOL_CALLS or rounds >= MAX_TOOL_ROUNDS:
                    hit_limit = True
                messages.append(ChatMessage(role="system", content=final_instruction()))
                response = request(None)
                break
    except ProviderError as exc:
        return _failed(exc, started_at, clock, attempts, rounds, calls, executions, usage, provider_name, model, monotonic_start)
    except _Stop as exc:
        if exc.code == "TIMEOUT":
            return _failed(
                ProviderError("TIMEOUT", "The financial model timed out. Your ledger was not changed.", retryable=True),
                started_at, clock, attempts, rounds, calls, executions, usage, provider_name, model, monotonic_start,
            )
        return _from_evidence(
            evidence, assumptions, warnings, executions, usage, started_at, clock,
            attempts, rounds, calls, provider_name, model, monotonic_start, status="tool_limit",
        )

    if response.tool_calls:
        hit_limit = True
        grounded = _ground(None, evidence, assumptions, warnings, clock)
        model_reply = None
    else:
        grounded = _ground(response.content, evidence, assumptions, warnings, clock)
        model_reply = response.content
    status = "tool_limit" if hit_limit else "completed"
    reply = grounded.reply
    if status == "tool_limit" and "tool-call limit" not in reply.lower() and "tool limit" not in reply.lower():
        reply = "The analysis stopped because the tool-call limit was reached. " + reply
    result = _pack(
        grounded, reply, executions, usage, started_at, clock, attempts, rounds, calls,
        provider_name, model, monotonic_start, status=status, provider_failed=False, error_code=None,
        model_reply=model_reply,
    )
    if grounding == "passthrough":
        result.reply = unvalidated_reply(model_reply)
        result.grounding_status = "passthrough"
        result.fallback_reason = None
    return result


def unvalidated_reply(content: str | None) -> str:
    answer = extract_model_answer(content)
    if answer is not None:
        return answer.reply
    return content or ""


def _messages(clock: Clock, history: list[HistoryMessage], user_message: str) -> list[ChatMessage]:
    selected = history[-MAX_HISTORY_MESSAGES:]
    while len(selected) > 1 and sum(len(item.content) for item in selected) > HISTORY_CHAR_BUDGET:
        selected = selected[1:]
    if len(selected) == 1 and len(selected[0].content) > HISTORY_CHAR_BUDGET:
        selected = [HistoryMessage(selected[0].role, selected[0].content[:HISTORY_CHAR_BUDGET])]
    messages = [ChatMessage(role="system", content=build_system_prompt(clock.today_hk()))]
    messages.extend(ChatMessage(role=item.role, content=item.content) for item in selected)
    messages.append(ChatMessage(role="user", content=user_message))
    return messages


def _unique_calls(calls: list[ToolCall], seen: set[str]) -> list[ToolCall]:
    unique: list[ToolCall] = []
    for index, call in enumerate(calls, start=len(seen) + 1):
        call_id = call.id.strip() or f"local_{index}"
        if call_id in seen:
            continue
        seen.add(call_id)
        unique.append(ToolCall(id=call_id, name=call.name, arguments=call.arguments))
    return unique


def _unique(items: list[str]) -> list[str]:
    result: list[str] = []
    for item in items:
        if item and item not in result:
            result.append(item)
    return result


def _from_evidence(
    evidence: list[EvidenceItem],
    assumptions: list[str],
    warnings: list[str],
    executions: list[ExecutedTool],
    usage: UsageTotals,
    started_at: datetime,
    clock: Clock,
    attempts: int,
    rounds: int,
    calls: int,
    provider_name: str,
    model: str,
    monotonic_start: float,
    *,
    status: str,
) -> TurnResult:
    grounded = _ground(None, evidence, assumptions, warnings, clock)
    reply = grounded.reply if evidence else "The analysis stopped before any financial evidence was collected."
    if status == "tool_limit":
        reply = "The analysis stopped because the tool-call limit was reached. " + reply
    return _pack(
        grounded, reply, executions, usage, started_at, clock, attempts, rounds, calls,
        provider_name, model, monotonic_start, status=status, provider_failed=False, error_code=None,
    )


def _failed(
    exc: ProviderError,
    started_at: datetime,
    clock: Clock,
    attempts: int,
    rounds: int,
    calls: int,
    executions: list[ExecutedTool],
    usage: UsageTotals,
    provider_name: str,
    model: str,
    monotonic_start: float,
) -> TurnResult:
    return TurnResult(
        reply=str(exc),
        grounding_status="unavailable",
        answer_kind="explanation",
        evidence=[],
        used_tools=[item.name for item in executions],
        confidence="not_applicable",
        assumptions=[],
        warnings=[],
        data_periods=[],
        data_period=None,
        status="provider_unavailable",
        provider_failed=True,
        error_code=exc.code,
        provider_request_count=attempts,
        tool_round_count=rounds,
        tool_call_count=calls,
        executions=executions,
        usage=usage,
        cost=_cost(model, usage),
        model=model,
        provider_name=provider_name,
        started_at=started_at,
        finished_at=clock.now_utc(),
        duration_ms=int((time.monotonic() - monotonic_start) * 1000),
    )


def _pack(
    grounded: GroundedAnswer,
    reply: str,
    executions: list[ExecutedTool],
    usage: UsageTotals,
    started_at: datetime,
    clock: Clock,
    attempts: int,
    rounds: int,
    calls: int,
    provider_name: str,
    model: str,
    monotonic_start: float,
    *,
    status: str,
    provider_failed: bool,
    error_code: str | None,
    model_reply: str | None = None,
) -> TurnResult:
    return TurnResult(
        reply=reply,
        grounding_status=grounded.grounding_status,
        answer_kind=grounded.answer_kind,
        evidence=grounded.evidence,
        used_tools=[item.name for item in executions],
        confidence=grounded.confidence,
        assumptions=grounded.assumptions,
        warnings=grounded.warnings,
        data_periods=grounded.data_periods,
        data_period=grounded.data_period,
        status=status,
        provider_failed=provider_failed,
        error_code=error_code,
        provider_request_count=attempts,
        tool_round_count=rounds,
        tool_call_count=calls,
        executions=executions,
        usage=usage,
        cost=_cost(model, usage),
        model=model,
        provider_name=provider_name,
        started_at=started_at,
        finished_at=clock.now_utc(),
        duration_ms=int((time.monotonic() - monotonic_start) * 1000),
        fallback_reason=grounded.fallback_reason,
        model_reply=model_reply,
    )


def _ground(
    content: str | None,
    evidence: list[EvidenceItem],
    assumptions: list[str],
    warnings: list[str],
    clock: Clock,
) -> GroundedAnswer:
    return ground_answer(
        content,
        evidence,
        tool_assumptions=assumptions,
        tool_warnings=warnings,
        allowed_dates=allowed_context_dates(clock.today_hk()),
    )


def _cost(model: str, usage: UsageTotals) -> CostEstimate | None:
    if usage.responses == 0:
        return None
    return estimate_cost(
        model,
        prompt_tokens=usage.prompt_tokens,
        completion_tokens=usage.completion_tokens,
        cached_tokens=usage.cached_for_estimate,
    )
