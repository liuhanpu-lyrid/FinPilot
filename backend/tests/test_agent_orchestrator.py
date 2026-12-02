import json
from datetime import datetime, timezone

from app.agent.mock_provider import MockProvider
from app.agent.orchestrator import HistoryMessage, run_turn, unvalidated_reply
from app.agent.prompts import build_system_prompt
from app.agent.provider import ProviderResponse, TokenUsage, ToolCall
from app.agent.registry import ExecutedTool
from app.core.clock import FixedClock


def _final(reply: str, kind: str = "explanation", cited: list[str] | None = None) -> ProviderResponse:
    return ProviderResponse(
        content=json.dumps(
            {
                "reply": reply,
                "answer_kind": kind,
                "cited_evidence_ids": cited or [],
                "assumptions": [],
                "warnings": [],
            }
        ),
        tool_calls=[],
        reasoning_content=None,
        finish_reason="stop",
        usage=TokenUsage(8, 4, 12, 0),
        model="deepseek-flash",
    )


def _call(name: str, arguments: dict[str, object], call_id: str) -> ProviderResponse:
    return ProviderResponse(
        content=None,
        tool_calls=[ToolCall(call_id, name, json.dumps(arguments))],
        reasoning_content="thinking" if name else None,
        finish_reason="tool_calls",
        usage=TokenUsage(5, 3, 8, 1),
        model="deepseek-flash",
    )


def _runner(name: str, arguments: str, evidence_start: int) -> ExecutedTool:
    del arguments
    evidence_id = f"ev_{evidence_start + 1}"
    from app.schemas.agent import EvidenceItem

    evidence = []
    if name != "delete_transaction":
        evidence.append(
            EvidenceItem(
                id=evidence_id,
                source_tool=name,
                metric="net_expense_cents",
                amount_cents=120_000,
                unit="hkd_cents",
                currency="HKD",
                origin="ledger",
                confidence="actual",
            )
        )
    return ExecutedTool(
        name=name,
        status="ok" if name != "delete_transaction" else "error",
        duration_ms=1,
        arguments={},
        model_content=json.dumps({"ok": name != "delete_transaction", "evidence": [item.model_dump(mode="json") for item in evidence]}),
        evidence=evidence,
        audit={"ok": True, "metrics": ["net_expense_cents"]},
        warnings=[],
        assumptions=[],
        provider_tool_call_id="",
    )


def _run(script: list[ProviderResponse], message: str = "How much?", *, thinking: bool = False, grounding: str = "enforce"):
    provider = MockProvider(script)
    clock = FixedClock(datetime(2026, 12, 2, 4, 0, tzinfo=timezone.utc))
    result = run_turn(
        provider=provider,
        runner=_runner,
        clock=clock,
        history=[],
        user_message=message,
        provider_name="mock",
        model="deepseek-flash",
        thinking_enabled=thinking,
        timeout_seconds=5,
        max_retries=0,
        grounding=grounding,
    )
    return result, provider


def test_system_prompt_resolves_last_month_in_hong_kong() -> None:
    prompt = build_system_prompt(FixedClock(datetime(2026, 12, 2, 4, 0, tzinfo=timezone.utc)).today_hk())
    assert "2026-11-01" in prompt
    assert "2026-12-01" in prompt
    assert "2026-12-03" in prompt
    assert "historical_mean_v1" in prompt


def test_tool_result_is_attached_once_with_the_provider_id() -> None:
    result, provider = _run(
        [
            _call("get_financial_snapshot", {"start_date": "2026-11-01", "end_date": "2026-12-01"}, "call_a"),
            _final("November signed net expense was HK$1,200.00.", "ledger", ["ev_1"]),
        ]
    )
    assert result.grounding_status == "grounded"
    assert result.used_tools == ["get_financial_snapshot"]
    second = provider.recorded[1]
    tool_messages = [message for message in second.messages if message.role == "tool"]
    assert len(tool_messages) == 1
    assert tool_messages[0].tool_call_id == "call_a"
    assert result.provider_request_count == 2


def test_seven_tool_batch_is_not_executed() -> None:
    calls = [ToolCall(f"call_{index}", "get_budget_status", '{"month":"2026-11"}') for index in range(7)]
    result, provider = _run(
        [
            ProviderResponse(None, calls, None, "tool_calls", TokenUsage(1, 1, 2, 0), "deepseek-flash"),
            _final("Please narrow the question."),
        ]
    )
    assert result.tool_call_count == 0
    assert result.status == "tool_limit"
    assert provider.recorded[1].tools is None
    assert all(message.role != "tool" for message in provider.recorded[1].messages)


def test_sixth_call_blocks_a_later_tool_request() -> None:
    first = [ToolCall(f"call_{index}", "list_categories", "{}") for index in range(6)]
    result, provider = _run(
        [
            ProviderResponse(None, first, None, "tool_calls", TokenUsage(1, 1, 2, 0), "deepseek-flash"),
            ProviderResponse(
                None,
                [ToolCall("call_extra", "get_budget_status", '{"month":"2026-11"}')],
                None,
                "tool_calls",
                TokenUsage(1, 1, 2, 0),
                "deepseek-flash",
            ),
        ]
    )
    assert result.tool_call_count == 6
    assert result.used_tools.count("list_categories") == 6
    assert "get_budget_status" not in result.used_tools
    assert result.status == "tool_limit"
    assert provider.recorded[-1].tools is None


def test_passthrough_keeps_an_amount_the_enforced_path_rejects() -> None:
    script = [
        _call("get_financial_snapshot", {}, "call_a"),
        _final("The total is HK$9,999.00.", "ledger", ["ev_1"]),
    ]
    enforced, _provider = _run(script)
    passed, _provider = _run(script, grounding="passthrough")
    assert enforced.grounding_status == "fallback"
    assert "HK$9,999.00" not in enforced.reply
    assert passed.grounding_status == "passthrough"
    assert passed.reply == "The total is HK$9,999.00."
    assert passed.fallback_reason is None
    assert unvalidated_reply(enforced.model_reply) == passed.reply


def test_unsupported_currency_falls_back_to_evidence() -> None:
    result, _provider = _run(
        [
            _call("get_financial_snapshot", {}, "call_a"),
            _final("The total is HK$9,999.00.", "ledger", ["ev_1"]),
        ]
    )
    assert result.grounding_status == "fallback"
    assert "HK$1,200.00" in result.reply
    assert "HK$9,999.00" not in result.reply
    assert result.evidence[0].amount_cents == 120_000


def test_financial_claim_without_tools_does_not_keep_the_amount() -> None:
    result, provider = _run([_final("You spent HK$10.00.", "ledger", [])])
    assert result.grounding_status == "fallback"
    assert "HK$10.00" not in result.reply
    assert "tool results" not in result.reply
    assert all("tool results" not in warning for warning in result.warnings)
    assert provider.recorded[0].tools is not None
    assert result.provider_request_count == 1


def test_follow_up_history_does_not_include_previous_tool_payloads() -> None:
    first, _provider = _run(
        [
            _call("get_financial_snapshot", {}, "call_a"),
            _final("November signed net expense was HK$1,200.00.", "ledger", ["ev_1"]),
        ]
    )
    provider = MockProvider(
        [
            _call("summarize_spending", {"group_by": "category"}, "call_b"),
            _final("Dining net expense was HK$1,200.00.", "ledger", ["ev_1"]),
        ]
    )
    clock = FixedClock(datetime(2026, 12, 2, 4, 0, tzinfo=timezone.utc))
    second = run_turn(
        provider=provider,
        runner=_runner,
        clock=clock,
        history=[
            HistoryMessage("user", "How much was November?"),
            HistoryMessage("assistant", first.reply),
        ],
        user_message="What about dining?",
        provider_name="mock",
        model="deepseek-flash",
        thinking_enabled=False,
        timeout_seconds=5,
        max_retries=0,
    )
    assert second.used_tools == ["summarize_spending"]
    opening = provider.recorded[0].messages
    assert [message.role for message in opening] == ["system", "user", "assistant", "user"]
    assert all(message.role != "tool" for message in opening)


def test_unknown_tool_is_rejected_and_duplicate_ids_are_sent_once() -> None:
    result, provider = _run(
        [
            ProviderResponse(
                None,
                [
                    ToolCall("same", "delete_transaction", "{}"),
                    ToolCall("same", "delete_transaction", "{}"),
                ],
                None,
                "tool_calls",
                TokenUsage(1, 1, 2, 0),
                "deepseek-flash",
            ),
            _final("I cannot change the ledger."),
        ]
    )
    assert result.used_tools == ["delete_transaction"]
    tool_messages = [message for message in provider.recorded[1].messages if message.role == "tool"]
    assert len(tool_messages) == 1
    assert "not available" in tool_messages[0].content.lower() or "ok\": false" in tool_messages[0].content.lower() or '"ok":false' in (tool_messages[0].content or "")
