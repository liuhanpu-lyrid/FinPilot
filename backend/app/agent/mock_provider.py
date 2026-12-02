from typing import Any

from app.agent.provider import ChatMessage, ProviderError, ProviderResponse, RecordedRequest


class MockProvider:
    """Deterministic scripted provider for tests. It does not call a network."""

    def __init__(self, script: list[ProviderResponse]) -> None:
        self.script = list(script)
        self.recorded: list[RecordedRequest] = []

    def complete(
        self,
        *,
        messages: list[ChatMessage],
        tools: list[dict[str, Any]] | None,
        timeout_seconds: float,
    ) -> ProviderResponse:
        del timeout_seconds
        self.recorded.append(RecordedRequest(messages=list(messages), tools=tools))
        if not self.script:
            raise ProviderError(
                "PROVIDER_UNAVAILABLE",
                "The scripted model has no remaining response.",
                retryable=False,
            )
        return self.script.pop(0)


class StubProvider:
    """Failure and malformed-response provider for tests."""

    def __init__(self, mode: str) -> None:
        self.mode = mode
        self.calls = 0

    def complete(
        self,
        *,
        messages: list[ChatMessage],
        tools: list[dict[str, Any]] | None,
        timeout_seconds: float,
    ) -> ProviderResponse:
        del messages, tools, timeout_seconds
        self.calls += 1
        if self.mode == "timeout":
            raise ProviderError(
                "TIMEOUT",
                "The financial model timed out. Your ledger was not changed.",
                retryable=True,
            )
        if self.mode == "connect":
            raise ProviderError(
                "CONNECTION",
                "The financial model could not be reached. Your ledger was not changed.",
                retryable=True,
            )
        if self.mode == "unauthorized":
            raise ProviderError(
                "PROVIDER_REJECTED",
                "The financial model rejected the request. Your ledger was not changed.",
                retryable=False,
            )
        if self.mode == "malformed":
            return ProviderResponse(
                content="not-json",
                tool_calls=[],
                reasoning_content=None,
                finish_reason="stop",
                usage=None,
                model="stub",
            )
        raise ProviderError(
            "PROVIDER_UNAVAILABLE",
            "The financial model could not be reached. Your ledger was not changed.",
            retryable=False,
        )
