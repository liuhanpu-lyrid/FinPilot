import json
import re
from datetime import date, timedelta

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.agent import DataPeriodOut, EvidenceItem, PrimaryPeriod

_CURRENCY = re.compile(
    r"(-?)\s*(HK\$|HKD|港币|港元)\s*(-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)",
)
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)

LEDGER_TOOLS = {
    "get_financial_snapshot",
    "list_transactions",
    "summarize_spending",
    "get_budget_status",
    "get_saved_goal",
    "list_savings_goals",
    "list_accounts",
}
ESTIMATE_TOOLS = {"forecast_cashflow", "list_savings_goals"}
SIMULATION_TOOLS = {"simulate_savings_plan"}
ANSWER_KINDS = {"clarification", "explanation", "ledger", "historical_estimate", "simulation"}
ALLOWED_KEYS = {"reply", "answer_kind", "cited_evidence_ids", "assumptions", "warnings"}

FALLBACK_NOTE = (
    "The model wording did not match the tool results, so the amounts below come directly from the financial services."
)
NO_EVIDENCE_NOTE = "No financial tool returned evidence for this question, so I cannot state an amount."
GENERIC_LABELS = {
    "statement_period",
    "shared_historical_capacity",
    "active_goals",
    "scenario",
    "historical_mean_v1",
}
ORIGIN_TEXT = {
    "ledger": "ledger fact",
    "user_assumption": "assumption",
    "historical_estimate": "historical estimate",
    "simulation": "simulation",
}
_DATE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")


class ModelAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reply: str
    answer_kind: str
    cited_evidence_ids: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class GroundedAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reply: str
    grounding_status: str
    answer_kind: str
    evidence: list[EvidenceItem]
    confidence: str
    assumptions: list[str]
    warnings: list[str]
    data_periods: list[DataPeriodOut]
    data_period: PrimaryPeriod | None
    fallback_reason: str | None = None


def format_hkd(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    absolute = abs(cents)
    return f"{sign}HK${absolute // 100:,}.{absolute % 100:02d}"


def extract_model_answer(content: str | None) -> ModelAnswer | None:
    if content is None:
        return None
    text = content.strip()
    if text.startswith("```"):
        text = _FENCE.sub("", text).strip()
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict) or set(payload) - ALLOWED_KEYS:
        return None
    try:
        answer = ModelAnswer.model_validate(payload)
    except ValueError:
        return None
    if answer.answer_kind not in ANSWER_KINDS:
        return None
    return answer


def currency_cents(text: str) -> list[int] | None:
    found: list[int] = []
    for match in _CURRENCY.finditer(text):
        leading, _symbol, number = match.groups()
        if leading == "-" and number.startswith("-"):
            return None
        if "." in number:
            fraction = number.split(".", 1)[1]
            if len(fraction) > 2:
                return None
        unsigned = number[1:] if number.startswith("-") else number
        whole_text, _, fraction_text = unsigned.partition(".")
        try:
            whole = int(whole_text.replace(",", ""))
            fraction = int(fraction_text.ljust(2, "0") or "0")
        except ValueError:
            return None
        cents = whole * 100 + fraction
        if leading == "-" or number.startswith("-"):
            cents = -cents
        found.append(cents)
    return found


def ground_answer(
    content: str | None,
    evidence: list[EvidenceItem],
    *,
    tool_assumptions: list[str],
    tool_warnings: list[str],
    allowed_dates: set[date] | None = None,
) -> GroundedAnswer:
    answer = extract_model_answer(content)
    if answer is None:
        return _fallback(evidence, tool_assumptions, tool_warnings, answer_kind="explanation", reason="invalid_json")
    cited = [item for item in evidence if item.id in set(answer.cited_evidence_ids)]
    if len(cited) != len(set(answer.cited_evidence_ids)):
        return _fallback(
            evidence, tool_assumptions, tool_warnings, answer_kind=answer.answer_kind, reason="unknown_citation"
        )
    amounts = currency_cents(answer.reply)
    if amounts is None or _unknown_amounts(amounts, evidence):
        return _fallback(
            evidence, tool_assumptions, tool_warnings, answer_kind=answer.answer_kind, reason="unknown_amount"
        )
    if answer.answer_kind == "clarification" and amounts:
        return _fallback(
            evidence, tool_assumptions, tool_warnings, answer_kind="clarification", reason="clarification_with_amount"
        )
    if not _kind_is_supported(answer.answer_kind, cited):
        return _fallback(
            evidence, tool_assumptions, tool_warnings, answer_kind=answer.answer_kind, reason="kind_mismatch"
        )
    if _entity_amount_mismatch(answer.reply, evidence):
        return _fallback(
            evidence, tool_assumptions, tool_warnings, answer_kind=answer.answer_kind, reason="entity_amount_mismatch"
        )
    if _unsupported_date(answer.reply, evidence, allowed_dates or set()):
        return _fallback(
            evidence, tool_assumptions, tool_warnings, answer_kind=answer.answer_kind, reason="unsupported_date"
        )
    known = {item.amount_cents for item in evidence if item.unit == "hkd_cents" and item.amount_cents is not None}
    assumptions = _merge(tool_assumptions, _without_unknown_money(answer.assumptions, known))
    warnings = _merge(tool_warnings, _without_unknown_money(answer.warnings, known))
    return GroundedAnswer(
        reply=answer.reply,
        grounding_status="grounded",
        answer_kind=answer.answer_kind,
        evidence=evidence,
        confidence=_confidence(answer.answer_kind, cited),
        assumptions=assumptions,
        warnings=warnings,
        data_periods=_periods(evidence),
        data_period=_primary_period(evidence),
        fallback_reason=None,
    )


def _kind_is_supported(kind: str, cited: list[EvidenceItem]) -> bool:
    if kind in {"clarification", "explanation"}:
        return True
    if kind == "ledger":
        return any(item.source_tool in LEDGER_TOOLS and item.unit == "hkd_cents" for item in cited)
    if kind == "historical_estimate":
        return any(item.source_tool in ESTIMATE_TOOLS and item.origin == "historical_estimate" for item in cited)
    if kind == "simulation":
        return any(item.source_tool in SIMULATION_TOOLS for item in cited)
    return False


def _without_unknown_money(lines: list[str], known: set[int]) -> list[str]:
    kept: list[str] = []
    for line in lines:
        amounts = currency_cents(line)
        if amounts is None or any(amount not in known for amount in amounts):
            continue
        kept.append(line)
    return kept


def _confidence(kind: str, cited: list[EvidenceItem]) -> str:
    if kind in {"clarification", "explanation"}:
        return "not_applicable"
    return _rollup(cited or [])


def _rollup(items: list[EvidenceItem]) -> str:
    if not items:
        return "not_applicable"
    ranks = [item.confidence for item in items]
    if "insufficient" in ranks:
        return "insufficient"
    if "low" in ranks:
        return "low"
    if "medium" in ranks:
        return "medium"
    if "actual" in ranks:
        return "actual"
    return "not_applicable"


def _fallback(
    evidence: list[EvidenceItem],
    assumptions: list[str],
    warnings: list[str],
    *,
    answer_kind: str,
    reason: str,
) -> GroundedAnswer:
    kind = answer_kind if answer_kind in ANSWER_KINDS else "explanation"
    concrete = _has_concrete_evidence(evidence)
    if not evidence:
        reply = NO_EVIDENCE_NOTE
        confidence = "not_applicable"
        warning_lines = list(warnings)
        reason = "no_evidence"
    elif not concrete:
        reply = deterministic_summary(evidence, claim=False)
        confidence = _rollup(evidence)
        kind = _kind_from_evidence(evidence)
        warning_lines = list(warnings)
    else:
        reply = deterministic_summary(evidence, claim=True)
        confidence = _rollup(evidence)
        kind = _kind_from_evidence(evidence)
        warning_lines = _merge(warnings, [FALLBACK_NOTE])
    return GroundedAnswer(
        reply=reply,
        grounding_status="fallback",
        answer_kind=kind,
        evidence=evidence,
        confidence=confidence,
        assumptions=list(assumptions),
        warnings=warning_lines,
        data_periods=_periods(evidence),
        data_period=_primary_period(evidence),
        fallback_reason=reason,
    )


def _kind_from_evidence(evidence: list[EvidenceItem]) -> str:
    origins = {item.origin for item in evidence}
    if "simulation" in origins:
        return "simulation"
    if "historical_estimate" in origins:
        return "historical_estimate"
    if "ledger" in origins or "user_assumption" in origins:
        return "ledger"
    return "explanation"


def _has_concrete_evidence(evidence: list[EvidenceItem]) -> bool:
    return any((item.unit == "hkd_cents" and item.amount_cents is not None) or bool(item.text_value) for item in evidence)


def deterministic_summary(evidence: list[EvidenceItem], *, claim: bool) -> str:
    lines = [FALLBACK_NOTE] if claim else []
    if not evidence:
        lines.append(NO_EVIDENCE_NOTE)
        return " ".join(lines)
    for item in evidence:
        period = _period_text(item)
        suffix = f" [{period}]" if period else ""
        origin = ORIGIN_TEXT.get(item.origin, item.origin)
        if item.unit == "hkd_cents":
            if item.amount_cents is None:
                lines.append(f"{item.metric}: insufficient data ({origin}){suffix}")
            else:
                lines.append(f"{item.metric}: {format_hkd(item.amount_cents)} ({origin}){suffix}")
        elif item.unit == "count" and item.amount_cents is not None:
            lines.append(f"{item.metric}: {item.amount_cents}{suffix}")
        elif item.text_value:
            lines.append(f"{item.metric}: {item.text_value} ({origin}){suffix}")
    conclusion = portfolio_conclusion(evidence)
    if conclusion:
        lines.append(conclusion)
    return "\n".join(lines)


def portfolio_conclusion(evidence: list[EvidenceItem]) -> str | None:
    found = {
        item.metric: item
        for item in evidence
        if item.metric in {"shared_capacity_cents", "active_required_per_month_cents", "aggregate_gap_cents"}
    }
    if len(found) < 3:
        return None
    shared = found["shared_capacity_cents"].amount_cents
    required = found["active_required_per_month_cents"].amount_cents
    gap = found["aggregate_gap_cents"].amount_cents
    goal_bits = [
        f"{item.period_label} {format_hkd(item.amount_cents)} per month"
        for item in evidence
        if item.metric == "required_per_month_cents"
        and item.amount_cents is not None
        and item.period_label
        and _bindable_label(item.period_label)
    ]
    prefix = f"{'; '.join(goal_bits)}. " if goal_bits else ""
    if shared is None or required is None or gap is None:
        return prefix + "Confirmed history is insufficient, so joint feasibility is not calculated."
    totals = (
        f"Combined monthly requirement {format_hkd(required)}. "
        f"Shared historical capacity {format_hkd(shared)}. "
    )
    if gap > 0:
        return (
            prefix
            + "The confirmed historical mean does not cover these active goals at the same time. "
            + totals
            + f"The shortfall is {format_hkd(gap)}. This is not a guarantee."
        )
    return (
        prefix
        + "The confirmed historical mean can cover these active goals at the same time. "
        + totals
        + "This is not a guarantee."
    )


def _period_text(item: EvidenceItem) -> str:
    parts: list[str] = []
    if item.period_label:
        parts.append(item.period_label)
    if item.period_start is not None and item.period_end_exclusive is not None:
        parts.append(f"{item.period_start.isoformat()} to {item.period_end_exclusive.isoformat()} exclusive")
    return "; ".join(parts)


def _unknown_amounts(amounts: list[int], evidence: list[EvidenceItem]) -> bool:
    known = {item.amount_cents for item in evidence if item.unit == "hkd_cents" and item.amount_cents is not None}
    return any(amount not in known for amount in amounts)


def _bindable_label(label: str) -> bool:
    text = label.strip()
    if len(text) < 3 or text.casefold() in GENERIC_LABELS or text.startswith("as_of:"):
        return False
    if re.fullmatch(r"\d{4}-\d{2}(?:-\d{2})?", text):
        return False
    return any(character.isalpha() for character in text)


def _entity_amount_mismatch(reply: str, evidence: list[EvidenceItem]) -> bool:
    grouped: dict[str, set[int]] = {}
    for item in evidence:
        if item.unit != "hkd_cents" or item.amount_cents is None or not item.period_label:
            continue
        if not _bindable_label(item.period_label):
            continue
        grouped.setdefault(item.period_label.casefold(), set()).add(item.amount_cents)
    if not grouped:
        return False
    labels = sorted(grouped, key=len, reverse=True)
    for sentence in _SENTENCE_SPLIT.split(reply):
        folded = sentence.casefold()
        present = [label for label in labels if re.search(rf"(?<!\w){re.escape(label)}(?!\w)", folded)]
        if not present:
            continue
        amounts = currency_cents(sentence)
        if not amounts:
            continue
        allowed: set[int] = set()
        for label in present:
            allowed.update(grouped[label])
        if any(amount not in allowed for amount in amounts):
            return True
    return False


def _unsupported_date(reply: str, evidence: list[EvidenceItem], allowed: set[date]) -> bool:
    permitted = set(allowed)
    for item in evidence:
        if item.period_start is None or item.period_end_exclusive is None:
            continue
        cursor = item.period_start
        guard = 0
        while cursor <= item.period_end_exclusive and guard < 800:
            permitted.add(cursor)
            cursor += timedelta(days=1)
            guard += 1
    for match in _DATE.findall(reply):
        try:
            found = date.fromisoformat(match)
        except ValueError:
            return True
        if found not in permitted:
            return True
    return False


def _periods(evidence: list[EvidenceItem]) -> list[DataPeriodOut]:
    periods: list[DataPeriodOut] = []
    seen: set[tuple[str, date | None, date | None, str]] = set()
    for item in evidence:
        if item.period_start is None and item.period_end_exclusive is None and not item.period_label:
            continue
        label = item.period_label or "statement_period"
        key = (item.source_tool, item.period_start, item.period_end_exclusive, label)
        if key in seen:
            continue
        seen.add(key)
        periods.append(
            DataPeriodOut(
                source_tool=item.source_tool,
                start=item.period_start,
                end_exclusive=item.period_end_exclusive,
                label=label,
            )
        )
    return periods


def _primary_period(evidence: list[EvidenceItem]) -> PrimaryPeriod | None:
    ranges = {
        (item.period_start, item.period_end_exclusive)
        for item in evidence
        if item.period_start is not None and item.period_end_exclusive is not None
    }
    if len(ranges) != 1:
        return None
    start, end_exclusive = next(iter(ranges))
    if start is None or end_exclusive is None:
        return None
    return PrimaryPeriod(start=start, end_exclusive=end_exclusive)


def _merge(left: list[str], right: list[str]) -> list[str]:
    merged: list[str] = []
    for item in [*left, *right]:
        if item and item not in merged:
            merged.append(item)
    return merged
