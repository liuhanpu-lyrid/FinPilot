import json
from datetime import date, timedelta
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.ledger import Account, Category
from app.schemas.agent import Confidence, EvidenceItem, EvidenceUnit, Origin
from app.services.seed import DEFAULT_USER_ID

MAX_TOOL_JSON = 16_000
MAX_AUDIT_JSON = 4_000
MAX_ARGUMENT_CHARS = 8_000


class ToolModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ToolOutcome:
    def __init__(
        self,
        *,
        ok: bool,
        code: str,
        message: str,
        summary: dict[str, Any],
        evidence: list[EvidenceItem],
        warnings: list[str],
        assumptions: list[str],
        row_count: int = 0,
    ) -> None:
        self.ok = ok
        self.code = code
        self.message = message
        self.summary = summary
        self.evidence = evidence
        self.warnings = warnings
        self.assumptions = assumptions
        self.row_count = row_count


def failure(code: str, message: str, evidence: list[EvidenceItem] | None = None) -> ToolOutcome:
    return ToolOutcome(
        ok=False,
        code=code,
        message=message,
        summary={},
        evidence=evidence or [],
        warnings=[],
        assumptions=[],
    )


def money_evidence(
    *,
    source_tool: str,
    metric: str,
    amount_cents: int | None,
    origin: Origin,
    confidence: Confidence,
    period_start: date | None = None,
    period_end_exclusive: date | None = None,
    period_label: str | None = None,
    assumptions: list[str] | None = None,
    warnings: list[str] | None = None,
) -> EvidenceItem:
    return EvidenceItem(
        id="pending",
        source_tool=source_tool,
        metric=metric,
        amount_cents=amount_cents,
        unit="hkd_cents",
        currency="HKD",
        period_start=period_start,
        period_end_exclusive=period_end_exclusive,
        period_label=period_label,
        origin=origin,
        confidence=confidence,
        assumptions=assumptions or [],
        warnings=warnings or [],
    )


def count_evidence(
    *,
    source_tool: str,
    metric: str,
    count: int,
    period_start: date | None = None,
    period_end_exclusive: date | None = None,
    period_label: str | None = None,
) -> EvidenceItem:
    return EvidenceItem(
        id="pending",
        source_tool=source_tool,
        metric=metric,
        amount_cents=count,
        unit="count",
        origin="ledger",
        confidence="actual",
        period_start=period_start,
        period_end_exclusive=period_end_exclusive,
        period_label=period_label,
    )


def text_evidence(
    *,
    source_tool: str,
    metric: str,
    text_value: str,
    unit: EvidenceUnit,
    origin: Origin,
    confidence: Confidence,
    period_start: date | None = None,
    period_end_exclusive: date | None = None,
    period_label: str | None = None,
) -> EvidenceItem:
    return EvidenceItem(
        id="pending",
        source_tool=source_tool,
        metric=metric,
        unit=unit,
        origin=origin,
        confidence=confidence,
        text_value=text_value,
        period_start=period_start,
        period_end_exclusive=period_end_exclusive,
        period_label=period_label,
    )


def assign_evidence_ids(evidence: list[EvidenceItem], start: int) -> list[EvidenceItem]:
    assigned: list[EvidenceItem] = []
    number = start
    for item in evidence:
        number += 1
        assigned.append(item.model_copy(update={"id": f"ev_{number}"}))
    return assigned


def require_account(session: Session, account_id: str | None) -> None:
    if account_id is None:
        return
    account = session.get(Account, account_id)
    if account is None or account.user_id != DEFAULT_USER_ID:
        raise AppError("NOT_FOUND", "Account was not found", 404)


def require_category(session: Session, category_id: str | None) -> None:
    if category_id is None:
        return
    category = session.get(Category, category_id)
    if category is None or category.user_id != DEFAULT_USER_ID:
        raise AppError("NOT_FOUND", "Category was not found", 404)


def ensure_range(start: date, end_exclusive: date, today: date) -> None:
    if start >= end_exclusive:
        raise AppError("VALIDATION_ERROR", "start_date must be before end_date", 400)
    if (end_exclusive - start).days > 366:
        raise AppError("VALIDATION_ERROR", "Date range cannot exceed 366 days", 400)
    if end_exclusive > today + timedelta(days=1):
        raise AppError("VALIDATION_ERROR", "end_date cannot be after tomorrow in Asia/Hong_Kong", 400)


def includes_today(start: date, end_exclusive: date, today: date) -> bool:
    return start <= today < end_exclusive


def clip(value: str | None, limit: int) -> str | None:
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    if len(text) <= limit:
        return text
    return text[:limit]


def expect_int(value: object, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise AppError("HTTP_ERROR", f"Financial service returned an invalid {field}", 500)
    return value


def expect_optional_int(value: object, field: str) -> int | None:
    if value is None:
        return None
    return expect_int(value, field)


def expect_str(value: object, field: str) -> str:
    if not isinstance(value, str):
        raise AppError("HTTP_ERROR", f"Financial service returned an invalid {field}", 500)
    return value


def confidence_label(value: object, status: object) -> Confidence:
    if status == "insufficient_data" or value is None:
        return "insufficient"
    if value == "low":
        return "low"
    if value == "medium":
        return "medium"
    return "not_applicable"


def render_tool_content(outcome: ToolOutcome) -> tuple[str, bool]:
    truncated = False

    def payload(evidence: list[EvidenceItem], summary: dict[str, Any]) -> str:
        body = {
            "ok": outcome.ok,
            "code": outcome.code,
            "message": outcome.message,
            "untrusted_data": True,
            "warnings": outcome.warnings,
            "assumptions": outcome.assumptions,
            "summary": summary,
            "evidence": [item.model_dump(mode="json") for item in evidence],
        }
        return json.dumps(body, separators=(",", ":"), default=str)

    summary = dict(outcome.summary)
    evidence = outcome.evidence
    encoded = payload(evidence, summary)
    if len(encoded) <= MAX_TOOL_JSON:
        return encoded, truncated
    truncated = True
    for key in ("rows", "groups", "allocations", "goals"):
        summary.pop(key, None)
    summary["truncated"] = True
    encoded = payload(evidence, summary)
    if len(encoded) <= MAX_TOOL_JSON:
        return encoded, truncated
    kept = list(evidence)
    while len(kept) > 1 and len(payload(kept, summary)) > MAX_TOOL_JSON:
        kept = kept[: max(1, len(kept) // 2)]
    encoded = payload(kept, summary)
    if len(encoded) <= MAX_TOOL_JSON:
        return encoded, truncated
    return payload([], {"truncated": True}), True


def audit_summary(outcome: ToolOutcome, *, truncated: bool) -> dict[str, Any]:
    periods: list[dict[str, str | None]] = []
    seen: set[tuple[str | None, str | None, str | None]] = set()
    for item in outcome.evidence:
        start = item.period_start.isoformat() if item.period_start else None
        end = item.period_end_exclusive.isoformat() if item.period_end_exclusive else None
        label = None if item.metric.startswith("merchant_") else item.period_label
        key = (start, end, label)
        if key in seen:
            continue
        seen.add(key)
        periods.append({"start": start, "end_exclusive": end, "label": label})
    body: dict[str, Any] = {
        "ok": outcome.ok,
        "code": outcome.code,
        "truncated": truncated,
        "row_count": outcome.row_count,
        "metrics": sorted({item.metric for item in outcome.evidence}),
        "periods": periods[:20],
    }
    encoded = json.dumps(body, separators=(",", ":"))
    if len(encoded) <= MAX_AUDIT_JSON:
        return body
    body["periods"] = []
    body["truncated"] = True
    return body


def validation_message(exc: ValidationError) -> str:
    parts: list[str] = []
    for item in exc.errors()[:5]:
        loc = ".".join(str(part) for part in item.get("loc", []))
        parts.append(f"{loc}: {item.get('msg', 'invalid')}")
    return "; ".join(parts)[:500] or "Tool arguments were invalid."


def parse_arguments(raw: str) -> dict[str, Any]:
    if len(raw) > MAX_ARGUMENT_CHARS:
        raise AppError("VALIDATION_ERROR", "Tool arguments are too large", 400)
    if not raw.strip():
        return {}
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise AppError("VALIDATION_ERROR", "Tool arguments must be a JSON object", 400) from exc
    if not isinstance(payload, dict):
        raise AppError("VALIDATION_ERROR", "Tool arguments must be a JSON object", 400)
    return payload


def strict_limit(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("limit must be an integer")
    if not 1 <= value <= 100:
        raise ValueError("limit must be from 1 to 100")
    return value


class LimitedInput(ToolModel):
    limit: int = 20

    @field_validator("limit", mode="before")
    @classmethod
    def check_limit(cls, value: object) -> int:
        if value is None:
            return 20
        return strict_limit(value)
