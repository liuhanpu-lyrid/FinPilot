from datetime import date, datetime
from typing import Any, Literal

from pydantic import Field, field_validator

from app.schemas.analytics import ApiModel

Availability = Literal["not_configured", "configured"]
AnswerKind = Literal["clarification", "explanation", "ledger", "historical_estimate", "simulation"]
GroundingStatus = Literal["grounded", "fallback", "unavailable"]
Confidence = Literal["actual", "low", "medium", "insufficient", "not_applicable"]
Origin = Literal["ledger", "user_assumption", "historical_estimate", "simulation"]
EvidenceUnit = Literal["hkd_cents", "count", "percent_text", "boolean", "text"]
TurnStatus = Literal["completed", "tool_limit", "provider_unavailable"]


class EvidenceItem(ApiModel):
    id: str
    source_tool: str
    metric: str
    amount_cents: int | None = None
    unit: EvidenceUnit
    currency: Literal["HKD"] | None = None
    period_start: date | None = None
    period_end_exclusive: date | None = None
    period_label: str | None = None
    origin: Origin
    confidence: Confidence
    text_value: str | None = None
    assumptions: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class DataPeriodOut(ApiModel):
    source_tool: str
    start: date | None = None
    end_exclusive: date | None = None
    label: str


class PrimaryPeriod(ApiModel):
    start: date
    end_exclusive: date


class SessionCreate(ApiModel):
    title: str | None = Field(default=None, max_length=80)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        text = value.strip()
        return text or None


class SessionSummary(ApiModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime


class SessionListResponse(ApiModel):
    items: list[SessionSummary]
    page: int
    page_size: int
    total: int


class ChatRequest(ApiModel):
    session_id: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1, max_length=2000)

    @field_validator("message")
    @classmethod
    def clean_message(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("message must not be blank")
        if len(text) > 2000:
            raise ValueError("message must be at most 2000 characters")
        return text


class ChatResponse(ApiModel):
    session_id: str
    reply: str
    grounding_status: GroundingStatus
    answer_kind: AnswerKind
    evidence: list[EvidenceItem]
    used_tools: list[str]
    data_periods: list[DataPeriodOut]
    data_period: PrimaryPeriod | None
    confidence: Confidence
    assumptions: list[str]
    warnings: list[str]
    trace_id: str
    status: TurnStatus
    fallback_reason: str | None = None
    model_reply: str | None = None


class AgentMessage(ApiModel):
    id: str
    role: Literal["user", "assistant"]
    content: str
    status: str
    created_at: datetime
    reply: ChatResponse | None = None


class MessageListResponse(ApiModel):
    items: list[AgentMessage]
    page: int
    page_size: int
    total: int


class AgentStatus(ApiModel):
    provider: str
    model: str
    thinking: Literal["disabled", "enabled"]
    availability: Availability
    credentials_present: bool


class TraceToolCall(ApiModel):
    tool_name: str
    status: str
    duration_ms: int
    argument_keys: list[str]
    result_summary: dict[str, Any]


class TraceResponse(ApiModel):
    trace_id: str
    provider: str
    model: str
    status: str
    duration_ms: int
    provider_request_count: int
    tool_round_count: int
    tool_call_count: int
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None
    cached_tokens: int | None
    estimated_cost_usd: str | None
    estimated_cost_usd_upper: str | None
    estimated_cost_basis: str | None
    billed_cost_usd: str | None
    tool_calls: list[TraceToolCall]
