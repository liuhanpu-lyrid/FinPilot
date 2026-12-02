from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass(frozen=True)
class TokenUsage:
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    cached_tokens: int | None = None


@dataclass
class ChatMessage:
    role: str
    content: str | None = None
    tool_calls: list[ToolCall] | None = None
    tool_call_id: str | None = None
    reasoning_content: str | None = None


@dataclass(frozen=True)
class ProviderResponse:
    content: str | None
    tool_calls: list[ToolCall]
    reasoning_content: str | None
    finish_reason: str
    usage: TokenUsage | None
    model: str


@dataclass
class UsageTotals:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cached_tokens: int = 0
    cache_split_complete: bool = True
    responses: int = 0

    def add(self, usage: TokenUsage | None) -> None:
        if usage is None:
            return
        self.responses += 1
        self.prompt_tokens += usage.prompt_tokens
        self.completion_tokens += usage.completion_tokens
        self.total_tokens += usage.total_tokens
        if usage.cached_tokens is None:
            self.cache_split_complete = False
        else:
            self.cached_tokens += usage.cached_tokens

    @property
    def cached_for_estimate(self) -> int | None:
        if self.responses == 0 or not self.cache_split_complete:
            return None
        return self.cached_tokens


class ProviderError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        retryable: bool,
        status_code: int | None = None,
    ) -> None:
        self.code = code
        self.retryable = retryable
        self.status_code = status_code
        super().__init__(message)


class LlmProvider(Protocol):
    def complete(
        self,
        *,
        messages: list[ChatMessage],
        tools: list[dict[str, Any]] | None,
        timeout_seconds: float,
    ) -> ProviderResponse: ...


def serialize_message(message: ChatMessage, *, include_reasoning: bool) -> dict[str, Any]:
    if message.role == "tool":
        return {
            "role": "tool",
            "tool_call_id": message.tool_call_id,
            "content": message.content or "",
        }
    payload: dict[str, Any] = {"role": message.role, "content": message.content}
    if message.role == "assistant" and message.tool_calls:
        payload["tool_calls"] = [
            {
                "id": call.id,
                "type": "function",
                "function": {"name": call.name, "arguments": call.arguments},
            }
            for call in message.tool_calls
        ]
    if include_reasoning and message.reasoning_content:
        payload["reasoning_content"] = message.reasoning_content
    return payload


@dataclass
class RecordedRequest:
    messages: list[ChatMessage] = field(default_factory=list)
    tools: list[dict[str, Any]] | None = None
