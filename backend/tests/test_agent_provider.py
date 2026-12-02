import json
from decimal import Decimal

import httpx
import pytest

from app.agent.deepseek import DeepSeekProvider
from app.agent.grounding import format_hkd
from app.agent.orchestrator import HistoryMessage, run_turn
from app.agent.pricing import estimate_cost
from app.agent.provider import ChatMessage, ProviderResponse, TokenUsage, ToolCall
from app.agent.registry import ExecutedTool
from app.core.clock import Clock
from app.core.config import get_settings
from app.core.logging import redact_text


def test_flash_and_pro_estimates_are_peak_bounds() -> None:
    flash = estimate_cost("deepseek-flash", prompt_tokens=1_000_000, completion_tokens=1_000_000, cached_tokens=None)
    assert flash.estimated_cost_basis == "peak_cache_miss_upper_bound"
    assert Decimal(flash.estimated_cost_usd or "0") == Decimal("1.50000000")
    split = estimate_cost("deepseek-flash", prompt_tokens=1_000_000, completion_tokens=1_000_000, cached_tokens=1_000_000)
    assert split.estimated_cost_basis == "peak_with_cache_split"
    assert Decimal(split.estimated_cost_usd or "0") == Decimal("1.20600000")
    assert Decimal(split.estimated_cost_usd_upper or "0") == Decimal("1.50000000")
    pro = estimate_cost("deepseek-v4-pro", prompt_tokens=1_000_000, completion_tokens=0, cached_tokens=None)
    assert Decimal(pro.estimated_cost_usd or "0") == Decimal("1.32000000")
    unknown = estimate_cost("retired-model", prompt_tokens=10, completion_tokens=10, cached_tokens=None)
    assert unknown.estimated_cost_usd is None
    assert unknown.estimated_cost_basis == "unknown_model"


def test_redaction_removes_the_configured_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINPILOT_LLM_API_KEY", "sk-test-secret-value-do-not-leak")
    get_settings.cache_clear()
    rendered = redact_text("Authorization: Bearer sk-test-secret-value-do-not-leak")
    assert "sk-test-secret-value-do-not-leak" not in rendered
    assert "[redacted]" in rendered
    get_settings.cache_clear()


def test_deepseek_protocol_disables_thinking_and_pairs_tool_ids() -> None:
    seen: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode())
        assert isinstance(body, dict)
        seen.append(body)
        assert request.headers["Authorization"] == "Bearer sk-test-secret-value"
        if len(seen) == 1:
            return httpx.Response(
                200,
                json={
                    "model": "deepseek-flash",
                    "choices": [
                        {
                            "finish_reason": "tool_calls",
                            "message": {
                                "role": "assistant",
                                "content": None,
                                "tool_calls": [
                                    {
                                        "id": "call_1",
                                        "type": "function",
                                        "function": {
                                            "name": "get_budget_status",
                                            "arguments": "{\"month\":\"2026-11\"}",
                                        },
                                    }
                                ],
                            },
                        }
                    ],
                    "usage": {
                        "prompt_tokens": 10,
                        "completion_tokens": 4,
                        "total_tokens": 14,
                        "prompt_cache_hit_tokens": 2,
                    },
                },
            )
        return httpx.Response(
            200,
            json={
                "model": "deepseek-flash",
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "role": "assistant",
                            "content": json.dumps(
                                {
                                    "reply": "No budget is set for that month.",
                                    "answer_kind": "explanation",
                                    "cited_evidence_ids": [],
                                    "assumptions": [],
                                    "warnings": [],
                                }
                            ),
                        },
                    }
                ],
                "usage": {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20, "prompt_cache_hit_tokens": 3},
            },
        )

    provider = DeepSeekProvider(
        base_url="https://api.deepseek.com",
        api_key="sk-test-secret-value",
        model="deepseek-flash",
        thinking_enabled=False,
        transport=httpx.MockTransport(handler),
    )

    def runner(name: str, arguments: str, evidence_start: int) -> ExecutedTool:
        del arguments, evidence_start
        return ExecutedTool(
            name=name,
            status="ok",
            duration_ms=1,
            arguments={"month": "2026-11"},
            model_content='{"ok":true,"evidence":[]}',
            evidence=[],
            audit={"ok": True, "metrics": []},
            warnings=[],
            assumptions=[],
            provider_tool_call_id="",
        )

    result = run_turn(
        provider=provider,
        runner=runner,
        clock=Clock(),
        history=[],
        user_message="What is my November budget?",
        provider_name="deepseek",
        model="deepseek-flash",
        thinking_enabled=False,
        timeout_seconds=5,
        max_retries=1,
    )
    assert result.provider_failed is False
    assert seen[0]["thinking"] == {"type": "disabled"}
    assert seen[0]["temperature"] == 0
    assert seen[0]["tool_choice"] == "auto"
    assert isinstance(seen[0]["tools"], list)
    assert "deepseek_web_search" not in json.dumps(seen[0]["tools"])
    assert len(seen) == 2
    second_messages = seen[1]["messages"]
    assert isinstance(second_messages, list)
    tool_messages = [item for item in second_messages if isinstance(item, dict) and item.get("role") == "tool"]
    assert len(tool_messages) == 1
    assert tool_messages[0]["tool_call_id"] == "call_1"
    assistant = next(item for item in second_messages if isinstance(item, dict) and item.get("tool_calls"))
    assert isinstance(assistant, dict)
    assert assistant["tool_calls"][0]["id"] == "call_1"
    assert result.cost is not None
    assert result.cost.estimated_cost_basis == "peak_with_cache_split"
    assert "HK$" not in result.reply or format_hkd(0) in result.reply


def test_retryable_status_is_tried_once_and_client_errors_are_not() -> None:
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        del request
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(503, json={"error": "busy"})
        return httpx.Response(
            200,
            json={
                "model": "deepseek-flash",
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "content": json.dumps(
                                {
                                    "reply": "Hello.",
                                    "answer_kind": "explanation",
                                    "cited_evidence_ids": [],
                                    "assumptions": [],
                                    "warnings": [],
                                }
                            )
                        },
                    }
                ],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            },
        )

    provider = DeepSeekProvider(
        base_url="https://api.deepseek.com",
        api_key="sk-test",
        model="deepseek-flash",
        thinking_enabled=False,
        transport=httpx.MockTransport(handler),
    )
    result = run_turn(
        provider=provider,
        runner=lambda name, arguments, evidence_start: ExecutedTool(
            name, "ok", 0, {}, "{}", [], {}, [], [], ""
        ),
        clock=Clock(),
        history=[HistoryMessage("user", "earlier")],
        user_message="Hello",
        provider_name="deepseek",
        model="deepseek-flash",
        thinking_enabled=False,
        timeout_seconds=5,
        max_retries=1,
    )
    assert calls["count"] == 2
    assert result.provider_request_count == 2
    assert result.reply == "Hello."

    rejected = {"count": 0}

    def reject(request: httpx.Request) -> httpx.Response:
        del request
        rejected["count"] += 1
        return httpx.Response(400, json={"error": "bad"})

    bad = DeepSeekProvider(
        base_url="https://api.deepseek.com",
        api_key="sk-test",
        model="deepseek-flash",
        thinking_enabled=False,
        transport=httpx.MockTransport(reject),
    )
    failed = run_turn(
        provider=bad,
        runner=lambda name, arguments, evidence_start: ExecutedTool(name, "ok", 0, {}, "{}", [], {}, [], [], ""),
        clock=Clock(),
        history=[],
        user_message="Hello",
        provider_name="deepseek",
        model="deepseek-flash",
        thinking_enabled=False,
        timeout_seconds=5,
        max_retries=1,
    )
    assert rejected["count"] == 1
    assert failed.provider_failed is True
    assert failed.error_code == "INVALID_REQUEST"
    assert failed.grounding_status == "unavailable"
    assert failed.tool_call_count == 0
    assert "bad" not in failed.reply


def test_provider_status_is_classified_without_leaking_the_key() -> None:
    def unauthorized(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(401, json={"error": {"message": "invalid key sk-test-secret"}})

    provider = DeepSeekProvider(
        base_url="https://api.deepseek.com",
        api_key="sk-test-secret",
        model="deepseek-flash",
        thinking_enabled=False,
        transport=httpx.MockTransport(unauthorized),
    )
    try:
        provider.complete(messages=[ChatMessage(role="user", content="ok")], tools=None, timeout_seconds=5)
    except Exception as exc:
        assert type(exc).__name__ == "ProviderError"
        assert exc.code == "AUTHENTICATION"  # type: ignore[attr-defined]
        assert exc.status_code == 401  # type: ignore[attr-defined]
        assert "sk-test-secret" not in str(exc)
    else:
        raise AssertionError("authentication failure was not raised")

    def offline(request: httpx.Request) -> httpx.Response:
        del request
        raise httpx.ConnectError("connection refused")

    disconnected = DeepSeekProvider(
        base_url="https://api.deepseek.com",
        api_key="sk-test-secret",
        model="deepseek-flash",
        thinking_enabled=False,
        transport=httpx.MockTransport(offline),
    )
    result = run_turn(
        provider=disconnected,
        runner=lambda name, arguments, evidence_start: ExecutedTool(name, "ok", 0, {}, "{}", [], {}, [], [], ""),
        clock=Clock(),
        history=[],
        user_message="How much did I spend?",
        provider_name="deepseek",
        model="deepseek-flash",
        thinking_enabled=False,
        timeout_seconds=5,
        max_retries=0,
    )
    assert result.error_code == "CONNECTION"
    assert result.grounding_status == "unavailable"
    assert result.tool_call_count == 0
    assert result.evidence == []
    assert "connect" in result.reply.lower()


def test_token_usage_type() -> None:
    usage = TokenUsage(1, 2, 3, None)
    assert usage.total_tokens == 3
    assert isinstance(ProviderResponse(None, [], None, "stop", usage, "deepseek-flash").usage, TokenUsage)
