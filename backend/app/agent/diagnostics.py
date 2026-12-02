"""Sanitized provider probes. They never return API keys or Authorization headers."""

import socket
import time
from typing import Any
from urllib.parse import urlparse

from app.agent.deepseek import DeepSeekProvider
from app.agent.provider import ChatMessage, ProviderError, ProviderResponse
from app.core.config import Settings
from app.core.logging import redact_text

PROTOCOL = {
    "checked_on": "2026-12-02",
    "documentation": "https://api-docs.deepseek.com/api/create-chat-completion",
    "tool_documentation": "https://api-docs.deepseek.com/guides/tool_calls",
    "pricing_documentation": "https://api-docs.deepseek.com/quick_start/pricing",
    "base_url": "https://api.deepseek.com",
    "endpoint": "/chat/completions",
    "models": ["deepseek-flash", "deepseek-v4-pro"],
    "thinking_when_omitted": "enabled",
    "finpilot_thinking": "disabled",
    "tool_choice": "auto",
    "tool_result_shape": "role=tool with the matching tool_call_id",
}


def configuration_report(settings: Settings) -> dict[str, Any]:
    base = settings.llm_base_url.strip()
    parsed = urlparse(base)
    key = settings.llm_api_key.strip()
    return {
        "status": "pass" if settings.llm_availability() == "configured" and key else "fail",
        "provider": settings.llm_provider.strip(),
        "base_url_host": parsed.hostname or "",
        "base_url_scheme": parsed.scheme,
        "model": settings.llm_model.strip(),
        "thinking": settings.llm_thinking,
        "timeout_seconds": settings.llm_timeout_seconds,
        "max_retries": settings.llm_max_retries,
        "credentials_present": bool(key),
        "credential_length": len(key),
        "protocol_matches_docs": parsed.scheme == "https" and parsed.hostname == "api.deepseek.com",
    }


def network_report(base_url: str, timeout_seconds: float = 5) -> dict[str, Any]:
    parsed = urlparse(base_url.strip())
    host = parsed.hostname or ""
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    started = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=timeout_seconds):
            return {
                "status": "pass",
                "host": host,
                "port": port,
                "latency_ms": _elapsed(started),
                "http_status": None,
                "exception_type": None,
                "detail": "tcp_connect",
            }
    except OSError as exc:
        return {
            "status": "fail",
            "host": host,
            "port": port,
            "latency_ms": _elapsed(started),
            "http_status": None,
            "exception_type": type(exc).__name__,
            "detail": redact_text(str(exc))[:240],
        }


def completion_report(provider: DeepSeekProvider, timeout_seconds: float) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        response = provider.complete(
            messages=[ChatMessage(role="user", content="Reply with the single word pong.")],
            tools=None,
            timeout_seconds=timeout_seconds,
        )
    except ProviderError as exc:
        return _failure("minimal_completion", exc, started)
    text = response.content or ""
    return {
        "status": "pass" if text.strip() else "fail",
        "latency_ms": _elapsed(started),
        "http_status": 200,
        "exception_type": None,
        "error_code": None,
        "detail": "empty_content" if not text.strip() else "completion_received",
        "response_model": response.model,
        "finish_reason": response.finish_reason,
        "usage": _usage(response),
    }


def tool_call_report(provider: DeepSeekProvider, timeout_seconds: float) -> tuple[dict[str, Any], ProviderResponse | None]:
    started = time.perf_counter()
    messages = [
        ChatMessage(
            role="user",
            content="Call the echo tool with value ping. Do not answer in prose before the tool call.",
        )
    ]
    try:
        response = provider.complete(messages=messages, tools=_ECHO_TOOL, timeout_seconds=timeout_seconds)
    except ProviderError as exc:
        return _failure("native_tool_call", exc, started), None
    names = [call.name for call in response.tool_calls]
    passed = "echo" in names and any(call.id for call in response.tool_calls)
    return {
        "status": "pass" if passed else "fail",
        "latency_ms": _elapsed(started),
        "http_status": 200,
        "exception_type": None,
        "error_code": None,
        "detail": "tool_call_received" if passed else "model_did_not_call_echo",
        "tool_names": names,
        "finish_reason": response.finish_reason,
        "usage": _usage(response),
    }, response


def round_trip_report(
    provider: DeepSeekProvider,
    timeout_seconds: float,
    first: ProviderResponse | None,
) -> dict[str, Any]:
    if first is None or not first.tool_calls:
        return {"status": "skip", "detail": "no_tool_call_to_continue", "latency_ms": None, "http_status": None}
    call = next((item for item in first.tool_calls if item.name == "echo"), first.tool_calls[0])
    messages = [
        ChatMessage(role="user", content="Call the echo tool with value ping."),
        ChatMessage(role="assistant", content=first.content, tool_calls=[call]),
        ChatMessage(role="tool", tool_call_id=call.id, content="pong-from-tool"),
    ]
    started = time.perf_counter()
    try:
        response = provider.complete(messages=messages, tools=_ECHO_TOOL, timeout_seconds=timeout_seconds)
    except ProviderError as exc:
        return _failure("tool_result_round_trip", exc, started)
    text = response.content or ""
    return {
        "status": "pass" if "pong-from-tool" in text else "fail",
        "latency_ms": _elapsed(started),
        "http_status": 200,
        "exception_type": None,
        "error_code": None,
        "detail": "tool_result_seen" if "pong-from-tool" in text else "tool_result_missing_from_reply",
        "finish_reason": response.finish_reason,
        "usage": _usage(response),
    }


def _failure(stage: str, exc: ProviderError, started: float) -> dict[str, Any]:
    cause = exc.__cause__
    return {
        "stage": stage,
        "status": "fail",
        "latency_ms": _elapsed(started),
        "http_status": exc.status_code,
        "exception_type": type(cause).__name__ if cause is not None else type(exc).__name__,
        "error_code": exc.code,
        "detail": redact_text(str(exc))[:240],
    }


def _usage(response: ProviderResponse) -> dict[str, int | None] | None:
    if response.usage is None:
        return None
    return {
        "prompt_tokens": response.usage.prompt_tokens,
        "completion_tokens": response.usage.completion_tokens,
        "total_tokens": response.usage.total_tokens,
        "cached_tokens": response.usage.cached_tokens,
    }


def _elapsed(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


_ECHO_TOOL = [
    {
        "type": "function",
        "function": {
            "name": "echo",
            "description": "Echo the supplied value.",
            "parameters": {
                "type": "object",
                "properties": {"value": {"type": "string"}},
                "required": ["value"],
                "additionalProperties": False,
            },
        },
    }
]
