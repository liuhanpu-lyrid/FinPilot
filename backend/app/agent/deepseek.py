import json
import logging
import re
from typing import Any

import httpx

from app.agent.provider import ChatMessage, ProviderError, ProviderResponse, TokenUsage, ToolCall, serialize_message

logger = logging.getLogger(__name__)

_MAX_TOKENS = 2048
_SECRET = re.compile(r"(?i)\bbearer\s+\S+")


class DeepSeekProvider:
    """OpenAI-compatible Chat Completions client for DeepSeek and compatible gateways."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        thinking_enabled: bool,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.thinking_enabled = thinking_enabled
        self.transport = transport

    def complete(
        self,
        *,
        messages: list[ChatMessage],
        tools: list[dict[str, Any]] | None,
        timeout_seconds: float,
    ) -> ProviderResponse:
        include_reasoning = self.thinking_enabled and bool(tools)
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [serialize_message(message, include_reasoning=include_reasoning) for message in messages],
            "max_tokens": _MAX_TOKENS,
            "thinking": {"type": "enabled" if self.thinking_enabled else "disabled"},
        }
        if not self.thinking_enabled:
            payload["temperature"] = 0
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        timeout = httpx.Timeout(connect=5.0, read=timeout_seconds, write=10.0, pool=5.0)
        try:
            with httpx.Client(timeout=timeout, transport=self.transport) as client:
                response = client.post(
                    f"{self.base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                    },
                    json=payload,
                )
        except httpx.TimeoutException as exc:
            _log_failure("TIMEOUT", None, exc)
            raise ProviderError(
                "TIMEOUT",
                "The financial model timed out. Your ledger was not changed.",
                retryable=True,
            ) from exc
        except httpx.TransportError as exc:
            _log_failure("CONNECTION", None, exc)
            raise ProviderError(
                "CONNECTION",
                "The server could not connect to the model provider. Your ledger was not changed.",
                retryable=True,
            ) from exc
        if response.status_code >= 400:
            failure = _failure_from_status(response.status_code, response.text, self.api_key)
            _log_failure(failure.code, failure.status_code, None)
            raise failure
        try:
            body = response.json()
        except json.JSONDecodeError as exc:
            raise ProviderError(
                "PROVIDER_UNAVAILABLE",
                "The financial model returned an unreadable response. Your ledger was not changed.",
                retryable=False,
            ) from exc
        if not isinstance(body, dict):
            raise ProviderError(
                "PROVIDER_UNAVAILABLE",
                "The financial model returned an unreadable response. Your ledger was not changed.",
                retryable=False,
            )
        return _parse_response(body, fallback_model=self.model)


def _failure_from_status(status: int, body: str, secret: str) -> ProviderError:
    detail = _sanitize(_provider_detail(body), secret)
    if status in {401, 403}:
        code = "AUTHENTICATION"
        message = "The model provider rejected the server credentials. Your ledger was not changed."
        retryable = False
    elif status == 402:
        code = "INSUFFICIENT_BALANCE"
        message = "The model provider account cannot accept this request. Your ledger was not changed."
        retryable = False
    elif status == 429:
        code = "RATE_LIMIT"
        message = "The model provider is rate limiting requests. Your ledger was not changed."
        retryable = True
    elif status in {400, 422}:
        code = "INVALID_REQUEST"
        message = "The model provider rejected the request as invalid. Your ledger was not changed."
        retryable = False
    elif status in {408, 504}:
        code = "TIMEOUT"
        message = "The financial model timed out. Your ledger was not changed."
        retryable = True
    elif status in {502, 503}:
        code = "PROVIDER_UNAVAILABLE"
        message = "The model provider is temporarily unavailable. Your ledger was not changed."
        retryable = True
    else:
        code = "PROVIDER_UNAVAILABLE"
        message = "The model provider returned an unexpected error. Your ledger was not changed."
        retryable = status >= 500
    if detail:
        logger.info("llm provider detail code=%s http=%s detail=%s", code, status, detail)
    return ProviderError(code, message, retryable=retryable, status_code=status)


def _provider_detail(body: str) -> str:
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return body[:240]
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict) and isinstance(error.get("message"), str):
            return error["message"]
        if isinstance(error, str):
            return error
    return body[:240]


def _sanitize(text: str, secret: str) -> str:
    if secret:
        text = text.replace(secret, "[redacted]")
    return _SECRET.sub("bearer [redacted]", text)[:240]


def _log_failure(code: str, status: int | None, exc: BaseException | None) -> None:
    logger.info(
        "llm provider failure code=%s http=%s exc=%s",
        code,
        status if status is not None else "-",
        type(exc).__name__ if exc is not None else "-",
    )


def _parse_response(body: dict[str, Any], *, fallback_model: str) -> ProviderResponse:
    choices = body.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise ProviderError(
            "PROVIDER_UNAVAILABLE",
            "The financial model returned an unreadable response. Your ledger was not changed.",
            retryable=False,
        )
    choice = choices[0]
    message = choice.get("message")
    if not isinstance(message, dict):
        raise ProviderError(
            "PROVIDER_UNAVAILABLE",
            "The financial model returned an unreadable response. Your ledger was not changed.",
            retryable=False,
        )
    content = message.get("content")
    if content is not None and not isinstance(content, str):
        content = None
    reasoning = message.get("reasoning_content")
    if reasoning is not None and not isinstance(reasoning, str):
        reasoning = None
    finish = choice.get("finish_reason")
    tool_calls = _parse_tool_calls(message.get("tool_calls"))
    model = body.get("model")
    return ProviderResponse(
        content=content,
        tool_calls=tool_calls,
        reasoning_content=reasoning,
        finish_reason=finish if isinstance(finish, str) else "",
        usage=_parse_usage(body.get("usage")),
        model=model if isinstance(model, str) and model else fallback_model,
    )


def _parse_tool_calls(value: object) -> list[ToolCall]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ProviderError(
            "PROVIDER_UNAVAILABLE",
            "The financial model returned an unreadable response. Your ledger was not changed.",
            retryable=False,
        )
    calls: list[ToolCall] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        function = item.get("function")
        if not isinstance(function, dict):
            continue
        name = function.get("name")
        if not isinstance(name, str) or not name:
            continue
        raw_arguments = function.get("arguments", "{}")
        if isinstance(raw_arguments, str):
            arguments = raw_arguments
        else:
            arguments = json.dumps(raw_arguments)
        call_id = item.get("id")
        calls.append(ToolCall(id=call_id if isinstance(call_id, str) else "", name=name, arguments=arguments))
    return calls


def _parse_usage(value: object) -> TokenUsage | None:
    if not isinstance(value, dict):
        return None
    prompt = value.get("prompt_tokens")
    completion = value.get("completion_tokens")
    total = value.get("total_tokens")
    if isinstance(prompt, bool) or not isinstance(prompt, int):
        return None
    if isinstance(completion, bool) or not isinstance(completion, int):
        return None
    if isinstance(total, bool) or not isinstance(total, int):
        total = prompt + completion
    cached = value.get("prompt_cache_hit_tokens")
    if cached is None and isinstance(value.get("prompt_tokens_details"), dict):
        cached = value["prompt_tokens_details"].get("cached_tokens")
    cached_tokens = cached if isinstance(cached, int) and not isinstance(cached, bool) else None
    return TokenUsage(
        prompt_tokens=prompt,
        completion_tokens=completion,
        total_tokens=total,
        cached_tokens=cached_tokens,
    )
