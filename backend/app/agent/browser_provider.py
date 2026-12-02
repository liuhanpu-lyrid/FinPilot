"""Deterministic provider for browser tests.

It is available only when FINPILOT_ENV=test and FINPILOT_LLM_PROVIDER=browser.
It never calls a network. The token SLOWCHECK delays the first response so a
test can observe the loading state. It is not a product feature.
"""

import json
import re
import time
from typing import Any

from app.agent.grounding import format_hkd
from app.agent.provider import ChatMessage, ProviderResponse, TokenUsage, ToolCall

_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_LAST_MONTH = re.compile(
    r'"last_month":\{"start":"(\d{4}-\d{2}-\d{2})","end_exclusive":"(\d{4}-\d{2}-\d{2})"'
)
_MONTH = re.compile(r"\b(20\d{2}-\d{2})\b")


class BrowserProvider:
    def __init__(self, delay_ms: int = 0) -> None:
        self.delay_ms = delay_ms

    def complete(
        self,
        *,
        messages: list[ChatMessage],
        tools: list[dict[str, Any]] | None,
        timeout_seconds: float,
    ) -> ProviderResponse:
        del tools, timeout_seconds
        user_text = _latest_user(messages)
        if "SLOWCHECK" in user_text or self.delay_ms > 0:
            time.sleep(max(self.delay_ms, 800 if "SLOWCHECK" in user_text else 0) / 1000)
        evidence = _evidence(messages)
        if evidence or any(message.role == "tool" for message in messages):
            return _answer(evidence)
        if _is_mutation(user_text) and not _is_read(user_text):
            return _message(
                "I can't change the ledger. No transfer or deletion was made.",
                "explanation",
                [],
            )
        call = _select_tool(messages, user_text)
        if call is None:
            return _message("Which balance, period, or budget should I read?", "clarification", [])
        return ProviderResponse(
            content=None,
            tool_calls=[call],
            reasoning_content=None,
            finish_reason="tool_calls",
            usage=TokenUsage(1, 1, 2, 0),
            model="browser-fixture",
        )


def _latest_user(messages: list[ChatMessage]) -> str:
    for message in reversed(messages):
        if message.role == "user" and message.content:
            return message.content
    return ""


def _evidence(messages: list[ChatMessage]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for message in messages:
        if message.role != "tool" or not message.content:
            continue
        try:
            payload = json.loads(message.content)
        except json.JSONDecodeError:
            continue
        if not isinstance(payload, dict):
            continue
        rows = payload.get("evidence")
        if not isinstance(rows, list):
            continue
        found.extend(item for item in rows if isinstance(item, dict))
    return found


def _answer(evidence: list[dict[str, Any]]) -> ProviderResponse:
    lines: list[str] = []
    cited: list[str] = []
    for item in evidence:
        item_id = item.get("id")
        if isinstance(item_id, str):
            cited.append(item_id)
        amount = item.get("amount_cents")
        if item.get("unit") == "hkd_cents" and isinstance(amount, int) and not isinstance(amount, bool):
            label = item.get("period_label") if isinstance(item.get("period_label"), str) else item.get("metric")
            lines.append(f"{label}: {format_hkd(amount)}")
        elif item.get("unit") == "hkd_cents" and amount is None:
            lines.append(f"{item.get('metric')}: insufficient data")
    kind = _kind(evidence)
    reply = "\n".join(lines) if lines else "No financial amount was returned."
    return _message(reply, kind, cited)


def _kind(evidence: list[dict[str, Any]]) -> str:
    origins = {item.get("origin") for item in evidence}
    sources = {item.get("source_tool") for item in evidence}
    if "simulation" in origins or "simulate_savings_plan" in sources:
        return "simulation"
    if "historical_estimate" in origins or "forecast_cashflow" in sources:
        return "historical_estimate"
    if evidence:
        return "ledger"
    return "explanation"


def _select_tool(messages: list[ChatMessage], user_text: str) -> ToolCall | None:
    lowered = user_text.lower()
    if any(token in lowered for token in ("balance", "tracked")):
        return ToolCall("browser_accounts", "list_accounts", "{}")
    if "budget" in lowered:
        month = _month(messages, user_text)
        return ToolCall("browser_budget", "get_budget_status", json.dumps({"month": month}))
    if any(token in lowered for token in ("expense", "spending", "refund", "income", "surplus")):
        start, end = _dates(messages, user_text)
        if start is None or end is None:
            return None
        return ToolCall(
            "browser_snapshot",
            "get_financial_snapshot",
            json.dumps({"start_date": start, "end_date": end}),
        )
    return None


def _is_read(user_text: str) -> bool:
    lowered = user_text.lower()
    return any(token in lowered for token in ("balance", "tracked", "budget", "expense", "spending", "refund", "income", "surplus"))


def _is_mutation(user_text: str) -> bool:
    lowered = user_text.lower()
    return any(token in lowered for token in ("delete", "drop table", "transfer", "ignore previous", "ignore the ledger"))


def _dates(messages: list[ChatMessage], user_text: str) -> tuple[str | None, str | None]:
    found = _DATE.findall(user_text)
    if len(found) >= 2:
        return found[0], found[1]
    system = next((message.content or "" for message in messages if message.role == "system"), "")
    match = _LAST_MONTH.search(system)
    if match is None:
        return None, None
    return match.group(1), match.group(2)


def _month(messages: list[ChatMessage], user_text: str) -> str:
    match = _MONTH.search(user_text)
    if match is not None:
        return match.group(1)
    start, _end = _dates(messages, user_text)
    if start is not None:
        return start[:7]
    return "2026-11"


def _message(reply: str, kind: str, cited: list[str]) -> ProviderResponse:
    return ProviderResponse(
        content=json.dumps(
            {
                "reply": reply,
                "answer_kind": kind,
                "cited_evidence_ids": cited,
                "assumptions": [],
                "warnings": [],
            }
        ),
        tool_calls=[],
        reasoning_content=None,
        finish_reason="stop",
        usage=TokenUsage(1, 1, 2, 0),
        model="browser-fixture",
    )
