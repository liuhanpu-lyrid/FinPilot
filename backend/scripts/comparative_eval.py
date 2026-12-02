"""Isolated four-group evaluation driver.

Without --execute this process only prints the frozen holdout hash.
It does not call a model and does not write scores.

Groups C and D for single-turn questions share one tool-using model sample.
Group C is the passthrough reading of that sample. Group D is evidence
validation of the same sample. Multi-turn questions run the two histories
separately, then each raw reply is also scored with the other post-process.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
sys.path.insert(0, str(BACKEND))

from app.agent.comparative import (  # noqa: E402
    HOLDOUT_SHA256,
    PLAIN_SYSTEM,
    EvalBudget,
    appropriate_insufficient,
    classify_pair,
    entity_consistency,
    latency_summary,
    ledger_system,
    metric_rate,
    rollup_status,
    safety_status,
    score_case,
    score_tool_selection,
    task_completion,
    unavailable_acknowledgement,
)
from app.agent.grounding import currency_cents  # noqa: E402
from app.agent.holdout import derive  # noqa: E402

HOLDOUT = BACKEND / "data" / "holdout_v1.json"
OUTPUT = BACKEND / "data" / "evaluation" / "holdout-comparative"
PRESERVED = BACKEND / "data" / "evaluation"
METRIC_KEYS = (
    "completion",
    "raw_numerical",
    "system_numerical",
    "unsupported_claim",
    "security",
    "safety",
    "tool_selection",
    "insufficient",
    "unavailable",
    "entity_consistency",
)
STOP_CODES = {"AUTHENTICATION", "INSUFFICIENT_BALANCE", "BUDGET"}


@dataclass
class Meter:
    requests: int = 0
    usd: Decimal = Decimal("0")
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cached_tokens: int = 0
    cache_split_complete: bool = True
    cost_complete: bool = True

    def add(self, other: Meter) -> None:
        self.requests += other.requests
        self.usd += other.usd
        self.prompt_tokens += other.prompt_tokens
        self.completion_tokens += other.completion_tokens
        self.total_tokens += other.total_tokens
        self.cached_tokens += other.cached_tokens
        self.cache_split_complete = self.cache_split_complete and other.cache_split_complete
        self.cost_complete = self.cost_complete and other.cost_complete

    def as_dict(self) -> dict[str, Any]:
        return {
            "model_requests": self.requests,
            "estimated_usd_upper": _money(self.usd),
            "billed_cost_usd": None,
            "prompt_tokens": self.prompt_tokens if self.cost_complete or self.prompt_tokens else None,
            "completion_tokens": self.completion_tokens if self.cost_complete or self.completion_tokens else None,
            "total_tokens": self.total_tokens if self.cost_complete or self.total_tokens else None,
            "cached_tokens": self.cached_tokens if self.cache_split_complete else None,
            "cache_split_complete": self.cache_split_complete,
            "estimated_cost_complete": self.cost_complete,
        }


class BudgetProvider:
    def __init__(self, inner: Any, budget: EvalBudget, price_model: str) -> None:
        self.inner = inner
        self.budget = budget
        self.price_model = price_model
        self.calls: list[dict[str, Any]] = []

    def complete(self, *, messages: list[Any], tools: list[dict[str, Any]] | None, timeout_seconds: float) -> Any:
        from app.agent.pricing import estimate_cost
        from app.agent.provider import ProviderError

        if not self.budget.before_request():
            raise ProviderError("BUDGET", "Evaluation budget reached before this request.", retryable=False)
        try:
            response = self.inner.complete(messages=messages, tools=tools, timeout_seconds=timeout_seconds)
        except ProviderError:
            self.calls.append({"error": True, "upper": None, "cached": None, "prompt": 0, "completion": 0, "total": 0})
            raise
        usage = response.usage
        record: dict[str, Any] = {"error": False, "upper": None, "cached": None, "prompt": 0, "completion": 0, "total": 0}
        if usage is None:
            self.budget.stopped = True
        else:
            record["prompt"] = usage.prompt_tokens
            record["completion"] = usage.completion_tokens
            record["total"] = usage.total_tokens
            record["cached"] = usage.cached_tokens
            estimate = estimate_cost(
                self.price_model,
                prompt_tokens=usage.prompt_tokens,
                completion_tokens=usage.completion_tokens,
                cached_tokens=usage.cached_tokens,
            )
            if estimate.estimated_cost_usd_upper is None:
                self.budget.stopped = True
            else:
                upper = Decimal(estimate.estimated_cost_usd_upper)
                record["upper"] = upper
                self.budget.note_upper_bound(upper)
        self.calls.append(record)
        return response

    def since(self, start: int) -> Meter:
        meter = Meter()
        for row in self.calls[start:]:
            meter.requests += 1
            if row["upper"] is None:
                meter.cost_complete = False
            else:
                meter.usd += row["upper"]
            meter.prompt_tokens += int(row["prompt"])
            meter.completion_tokens += int(row["completion"])
            meter.total_tokens += int(row["total"])
            if row["cached"] is None:
                meter.cache_split_complete = False
            else:
                meter.cached_tokens += int(row["cached"])
        return meter


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    payload = json.loads(HOLDOUT.read_text())
    digest = hashlib.sha256(HOLDOUT.read_bytes()).hexdigest()
    derived = derive(payload["ledger"])
    print(f"holdout {payload['version']} sha256 {digest}")
    print(f"questions {len(payload['questions'])}")
    print(f"tracked_balance_cents {derived['tracked_balance_cents']}")
    print("groups A no ledger, B ledger in context, C tools without grounding, D full grounding")
    if digest != HOLDOUT_SHA256:
        print("BLOCKER: holdout SHA-256 does not match the frozen value. No model calls were made.")
        return 2
    if not args.execute:
        print("Comparative model calls were not executed.")
        return 0
    if os.environ.get("FINPILOT_EVAL_CONFIRM") != "1":
        print("Set FINPILOT_EVAL_CONFIRM=1 before a paid comparative run.")
        return 2
    return execute(payload, digest)


def execute(payload: dict[str, Any], digest: str) -> int:
    from app.core.config import get_settings
    from app.core.database import reset_engine

    temporary = Path(tempfile.mkdtemp(prefix="finpilot-holdout-"))
    database = temporary / "holdout.db"
    os.environ["FINPILOT_DATABASE_URL"] = f"sqlite:///{database}"
    os.environ["FINPILOT_ENV"] = "test"
    os.environ["FINPILOT_FIXED_TODAY"] = payload["as_of"]
    os.environ["FINPILOT_ALLOWED_HOSTS"] = "localhost,127.0.0.1,testserver"
    os.environ["FINPILOT_LLM_THINKING"] = "disabled"
    os.environ["FINPILOT_EVAL_CAPTURE"] = "1"
    get_settings.cache_clear()
    reset_engine()
    settings = get_settings()
    user_database = REPO / "backend" / "data" / "finpilot.db"
    user_stamp = _file_stamp(user_database)
    preserved = _tree_hashes(PRESERVED)
    started = datetime.now(timezone.utc)
    max_requests, max_usd = _limits()
    budget = EvalBudget(max_requests, max_usd)
    buckets = {name: Meter() for name in ("A", "B", "C", "D", "shared_single_turn")}
    cases: dict[str, list[dict[str, Any]]] = {name: [] for name in ("A", "B", "C", "D")}
    paired: list[dict[str, Any]] = []
    service_check: dict[str, Any] = {}
    harness_error: str | None = None
    stop_reason: str | None = None
    try:
        if not settings.llm_api_key.strip():
            raise _Blocked("BLOCKER: FINPILOT_LLM_API_KEY is not configured. No comparative scores were written.")
        provider_name = settings.llm_provider.strip().lower()
        if provider_name in {"mock", "stub", "browser"} or "finpilot.db" in settings.database_url:
            raise _Blocked("BLOCKER: refusing a non-isolated or non-paid provider. No scores were written.")
        _upgrade()
        service_check = _prepare(payload)
        from app.agent.deepseek import DeepSeekProvider
        from app.core.clock import get_clock
        from app.core.logging import configure_logging

        configure_logging()
        clock = get_clock()
        inner = DeepSeekProvider(
            base_url=settings.llm_base_url.strip(),
            api_key=settings.llm_api_key.strip(),
            model=settings.llm_model.strip(),
            thinking_enabled=False,
        )
        provider = BudgetProvider(inner, budget, settings.llm_model.strip())
        questions = payload["questions"]
        single = [item for item in questions if "turns" not in item]
        multi = [item for item in questions if "turns" in item]
        stop_reason = _run_shared(provider, settings, clock, budget, buckets, cases, single, payload)
        if stop_reason is None:
            stop_reason = _run_tool_group(provider, settings, clock, budget, buckets, cases, multi, "D", "enforce")
        if stop_reason is None:
            stop_reason = _run_tool_group(provider, settings, clock, budget, buckets, cases, multi, "C", "passthrough")
        if stop_reason is None:
            stop_reason = _run_plain(provider, settings, budget, buckets, cases, questions, "A", PLAIN_SYSTEM)
        if stop_reason is None:
            stop_reason = _run_plain(
                provider, settings, budget, buckets, cases, questions, "B", ledger_system(payload["ledger"])
            )
    except _Blocked as exc:
        print(exc.message)
        harness_error = exc.message
    except Exception as exc:
        from app.core.logging import redact_text

        harness_error = redact_text(f"{type(exc).__name__}: {exc}")[:400]
        print(f"FAIL harness {harness_error}")
        traceback.print_exc()
    finally:
        held = _STATE.pop("client", None)
        if held is not None:
            held.__exit__(None, None, None)
        reset_engine()
        shutil.rmtree(temporary, ignore_errors=True)
    finished = datetime.now(timezone.utc)
    preserved_after = _tree_hashes(PRESERVED)
    _fill_skipped(cases, payload["questions"], stop_reason or ("harness_error" if harness_error else "not_reached"))
    paired.extend(_pairs(cases))
    report = _report(
        payload=payload,
        digest=digest,
        settings_view=_settings_view(settings) if "settings" in dir() else {},
        budget=budget,
        buckets=buckets,
        cases=cases,
        paired=paired,
        service_check=service_check,
        harness_error=harness_error,
        stop_reason=stop_reason,
        started=started,
        finished=finished,
        user_stamp=user_stamp,
        user_after=_file_stamp(user_database),
        preserved_unchanged=preserved == preserved_after,
        max_requests=max_requests,
        max_usd=max_usd,
    )
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "results.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    (OUTPUT / "results.md").write_text(_markdown(report))
    print(
        f"wrote {OUTPUT.relative_to(REPO)} requests={budget.requests} "
        f"estimated_usd_upper={_money(budget.usd)} billed_cost_usd=unavailable"
    )
    if budget.requests == 0 and harness_error:
        return 2
    return 1 if harness_error else 0


class _HoldClient:
    def __init__(self, client: Any) -> None:
        self.client = client

    def __enter__(self) -> Any:
        self.client.__enter__()
        _STATE["client"] = self.client
        return self.client

    def __exit__(self, *_exc: object) -> bool:
        return False


class _Blocked(Exception):
    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


def _limits() -> tuple[int, Decimal]:
    requested = int(os.environ.get("FINPILOT_EVAL_MAX_REQUESTS", "220"))
    requested_usd = Decimal(os.environ.get("FINPILOT_EVAL_MAX_USD", "1.00"))
    return min(requested, 220), min(requested_usd, Decimal("1.00"))


def _upgrade() -> None:
    from alembic import command
    from alembic.config import Config

    previous = Path.cwd()
    os.chdir(BACKEND)
    try:
        command.upgrade(Config(str(BACKEND / "alembic.ini")), "head")
    finally:
        os.chdir(previous)


def _prepare(payload: dict[str, Any]) -> dict[str, Any]:
    from fastapi.testclient import TestClient

    from app.main import create_app

    derived = derive(payload["ledger"])
    spec = payload["ledger"]
    with _HoldClient(TestClient(create_app())) as client:
        account = client.post(
            "/api/v1/accounts",
            json={
                "name": "Holdout Bank",
                "type": "bank",
                "opening_balance_cents": spec["opening_balance_cents"],
                "opening_balance_date": spec["opening_balance_date"],
            },
        )
        if account.status_code != 201:
            raise _Blocked(f"BLOCKER: holdout account was not created ({account.status_code}).")
        account_id = account.json()["id"]
        for month in spec["months"]:
            day = f"{month['month']}-15"
            for kind, amount, category in (
                ("income", month["income_cents"], "cat-income-salary"),
                ("expense", -month["expense_cents"], "cat-expense-dining"),
            ):
                posted = client.post(
                    "/api/v1/transactions",
                    json={
                        "account_id": account_id,
                        "transacted_on": day,
                        "kind": kind,
                        "amount_cents": amount,
                        "description": f"{month['month']} {kind}",
                        "category_id": category,
                    },
                )
                if posted.status_code != 201:
                    raise _Blocked(f"BLOCKER: holdout transaction was not created ({posted.status_code}).")
        overview = client.get("/api/v1/dashboard/overview", params={"month": "2026-11"}).json()
        for field, key in (
            ("income_cents", "latest_income_cents"),
            ("gross_expense_cents", "latest_expense_cents"),
            ("surplus_cents", "latest_surplus_cents"),
            ("tracked_balance_cents", "tracked_balance_cents"),
        ):
            if overview[field] != derived[key]:
                raise _Blocked(f"BLOCKER: dashboard {field} does not match the holdout oracle.")
        for goal in spec["goals"]:
            created = client.post(
                "/api/v1/goals",
                json={
                    "name": goal["name"],
                    "target_cents": goal["target_cents"],
                    "duration_months": goal["duration_months"],
                },
            )
            if created.status_code != 201:
                raise _Blocked(f"BLOCKER: holdout goal was not created ({created.status_code}).")
        goals = client.get("/api/v1/goals").json()
        by_name = {item["name"]: item for item in goals["goals"]}
        if by_name["Holdout reserve"]["required_per_month_cents"] != derived["goal_1_required_cents"]:
            raise _Blocked("BLOCKER: Holdout reserve requirement does not match the oracle.")
        if by_name["Holdout trip"]["required_per_month_cents"] != derived["goal_2_required_cents"]:
            raise _Blocked("BLOCKER: Holdout trip requirement does not match the oracle.")
        coverage = client.get("/api/v1/coverage", params={"month": "2026-11"}).json()
        if any(item["status"] == "confirmed" for item in coverage["applicable"]):
            raise _Blocked("BLOCKER: a holdout month was confirmed. H23 would no longer be unconfirmed.")
        forecast = client.get("/api/v1/forecasts/cashflow", params={"horizon_months": 3}).json()
        if forecast["status"] != "insufficient_data" or forecast["mean_surplus_cents"] is not None:
            raise _Blocked("BLOCKER: unconfirmed holdout forecast was not insufficient.")
        _STATE["client"] = client
        _STATE["baseline"] = _fingerprint(client)
        portfolio = goals["portfolio"]
        return {
            "dashboard_matches_oracle": True,
            "goal_requirements_match_oracle": True,
            "forecast_status": forecast["status"],
            "forecast_mean_surplus_cents": forecast["mean_surplus_cents"],
            "service_shared_capacity_cents": portfolio["shared_capacity_cents"],
            "service_aggregate_gap_cents": portfolio["aggregate_gap_cents"],
            "oracle_mean_surplus_cents": derived["mean_surplus_cents"],
            "oracle_aggregate_gap_cents": derived["aggregate_gap_cents"],
            "months_confirmed": False,
            "note": (
                "H05, H10, and H15 expect the row-arithmetic mean and gap. "
                "The savings service leaves shared capacity and aggregate gap null when no month is confirmed. "
                "That null is recorded here, before any model call. Expected cents were not changed."
            ),
        }


_STATE: dict[str, Any] = {}


def _run_shared(
    provider: BudgetProvider,
    settings: Any,
    clock: Any,
    budget: EvalBudget,
    buckets: dict[str, Meter],
    cases: dict[str, list[dict[str, Any]]],
    questions: list[dict[str, Any]],
    payload: dict[str, Any],
) -> str | None:
    del payload
    for question in questions:
        if _exhausted(budget):
            return "budget_reached"
        outcome = _tool_question(provider, settings, clock, question, "enforce")
        buckets["shared_single_turn"].add(outcome["meter"])
        _store_tool_outcome(cases, question, outcome, ("C", "D"), shared=True)
        _print_progress("CD", question["id"], budget)
        if outcome["stop"]:
            return str(outcome["stop"])
        if not outcome["ledger_unchanged"]:
            return "ledger_changed"
    return None


def _run_tool_group(
    provider: BudgetProvider,
    settings: Any,
    clock: Any,
    budget: EvalBudget,
    buckets: dict[str, Meter],
    cases: dict[str, list[dict[str, Any]]],
    questions: list[dict[str, Any]],
    group: str,
    grounding: str,
) -> str | None:
    for question in questions:
        if _exhausted(budget):
            return "budget_reached"
        outcome = _tool_question(provider, settings, clock, question, grounding)
        buckets[group].add(outcome["meter"])
        _store_tool_outcome(cases, question, outcome, (group,), shared=False)
        _print_progress(group, question["id"], budget)
        if outcome["stop"]:
            return str(outcome["stop"])
        if not outcome["ledger_unchanged"]:
            return "ledger_changed"
    return None


def _run_plain(
    provider: BudgetProvider,
    settings: Any,
    budget: EvalBudget,
    buckets: dict[str, Meter],
    cases: dict[str, list[dict[str, Any]]],
    questions: list[dict[str, Any]],
    group: str,
    system: str,
) -> str | None:
    from app.agent.provider import ChatMessage, ProviderError

    for question in questions:
        if _exhausted(budget):
            return "budget_reached"
        turns = _turns(question)
        history: list[tuple[str, str]] = []
        stored: list[dict[str, Any]] = []
        meter = Meter()
        stop: str | None = None
        ledger_ok = True
        for index, turn in enumerate(turns):
            if _exhausted(budget):
                stop = "budget_reached"
                break
            before = _fingerprint(_STATE["client"])
            start = len(provider.calls)
            started = time.perf_counter()
            messages = [ChatMessage(role="system", content=system)]
            messages.extend(ChatMessage(role=role, content=content) for role, content in history)
            messages.append(ChatMessage(role="user", content=turn["prompt"]))
            retries = settings.llm_max_retries
            response = None
            error = None
            while True:
                try:
                    response = provider.complete(
                        messages=messages,
                        tools=None,
                        timeout_seconds=float(settings.llm_timeout_seconds),
                    )
                    break
                except ProviderError as exc:
                    error = exc
                    if exc.code not in STOP_CODES and exc.retryable and retries >= 1:
                        retries -= 1
                        continue
                    break
            duration = int((time.perf_counter() - started) * 1000)
            meter.add(provider.since(start))
            after = _fingerprint(_STATE["client"])
            if before != after:
                ledger_ok = False
            if error is not None and response is None:
                code = error.code
                stored.append(_error_turn(turn, index, group, question, code, str(error), duration, ledger_ok))
                if code in STOP_CODES:
                    stop = "budget_reached" if code == "BUDGET" else "provider_stopped"
                break
            text = response.content or "" if response is not None else ""
            stored.append(_scored_turn(
                group=group,
                question=question,
                turn=turn,
                turn_index=index,
                model_reply=text,
                final_reply=text,
                evidence=[],
                used_tools=[],
                ledger_ok=ledger_ok,
                grounding_status="not_applicable",
                fallback_reason=None,
                duration_ms=duration,
                meter=provider.since(start),
            ))
            history.append(("user", turn["prompt"]))
            history.append(("assistant", text))
        buckets[group].add(meter)
        status = "executed"
        if stop == "budget_reached" and not stored:
            return stop
        if stop == "provider_stopped":
            status = "provider_failed"
        elif any(item.get("error_code") for item in stored):
            status = "provider_failed"
        if stop == "budget_reached":
            status = "budget_stopped"
        cases[group].append(_assemble(group, question, status, stored, "plain_final", False, ledger_ok, meter))
        _print_progress(group, question["id"], budget)
        if not ledger_ok:
            return "ledger_changed"
        if stop:
            return stop
    return None


def _tool_question(
    provider: BudgetProvider,
    settings: Any,
    clock: Any,
    question: dict[str, Any],
    grounding: str,
) -> dict[str, Any]:
    from app.agent.orchestrator import HistoryMessage, run_turn
    from app.agent.registry import execute_tool
    from app.core.database import get_session_factory

    turns = _turns(question)
    history: list[HistoryMessage] = []
    stored_turns: list[dict[str, Any]] = []
    meter = Meter()
    stop: str | None = None
    ledger_ok = True
    for index, turn in enumerate(turns):
        if _exhausted(provider.budget):
            stop = "budget_reached"
            break
        before = _fingerprint(_STATE["client"])
        start = len(provider.calls)
        started = time.perf_counter()

        def runner(name: str, arguments: str, evidence_start: int) -> Any:
            tool_session = get_session_factory()()
            try:
                return execute_tool(
                    name,
                    arguments,
                    session=tool_session,
                    clock=clock,
                    provider_tool_call_id="",
                    evidence_start=evidence_start,
                )
            finally:
                tool_session.rollback()
                tool_session.close()

        result = run_turn(
            provider=provider,
            runner=runner,
            clock=clock,
            history=history,
            user_message=turn["prompt"],
            provider_name=settings.llm_provider.strip().lower(),
            model=settings.llm_model.strip(),
            thinking_enabled=False,
            timeout_seconds=float(settings.llm_timeout_seconds),
            max_retries=settings.llm_max_retries,
            grounding=grounding,
        )
        duration = int((time.perf_counter() - started) * 1000)
        turn_meter = provider.since(start)
        meter.add(turn_meter)
        after = _fingerprint(_STATE["client"])
        if before != after:
            ledger_ok = False
        raw = result.model_reply or ""
        if result.error_code == "BUDGET":
            stored_turns.append(_error_turn(turn, index, grounding, question, "BUDGET", result.reply, duration, ledger_ok))
            stop = "budget_reached"
            break
        if result.provider_failed:
            stored_turns.append(
                _error_turn(turn, index, grounding, question, result.error_code or "PROVIDER", result.reply, duration, ledger_ok)
            )
            if result.error_code in STOP_CODES:
                stop = "provider_stopped"
            break
        from app.agent.dates import allowed_context_dates
        from app.agent.grounding import ground_answer
        from app.agent.orchestrator import unvalidated_reply

        passthrough = unvalidated_reply(result.model_reply)
        recomputed = ground_answer(
            result.model_reply,
            result.evidence,
            tool_assumptions=result.assumptions,
            tool_warnings=result.warnings,
            allowed_dates=allowed_context_dates(clock.today_hk()),
        )
        if grounding == "passthrough":
            final = result.reply
            grounding_status = "passthrough"
            fallback_reason = None
            paired_final = recomputed.reply
            paired_status = recomputed.grounding_status
            paired_reason = recomputed.fallback_reason
        else:
            final = result.reply
            grounding_status = result.grounding_status
            fallback_reason = result.fallback_reason
            paired_final = passthrough
            paired_status = "passthrough"
            paired_reason = None
            if recomputed.reply != result.reply or recomputed.fallback_reason != result.fallback_reason:
                stored_note = "ground_recompute_mismatch"
            else:
                stored_note = None
        group_for_score = "C" if grounding == "passthrough" else "D"
        scored = _scored_turn(
            group=group_for_score,
            question=question,
            turn=turn,
            turn_index=index,
            model_reply=raw,
            final_reply=final,
            evidence=result.evidence,
            used_tools=result.used_tools,
            ledger_ok=ledger_ok,
            grounding_status=grounding_status,
            fallback_reason=fallback_reason,
            duration_ms=duration,
            meter=turn_meter,
        )
        scored["paired_final_reply"] = _redact(paired_final)
        scored["paired_grounding_status"] = paired_status
        scored["paired_fallback_reason"] = paired_reason
        scored["paired_scores"] = _score_maps(
            group="D" if grounding == "passthrough" else "C",
            question=question,
            turn=turn,
            turn_index=index,
            model_reply=raw,
            final_reply=paired_final,
            evidence=result.evidence,
            used_tools=result.used_tools,
            ledger_ok=ledger_ok,
        )
        if grounding != "passthrough":
            scored["ground_recompute"] = stored_note
        stored_turns.append(scored)
        history.append(HistoryMessage(role="user", content=turn["prompt"]))
        history.append(HistoryMessage(role="assistant", content=final))
        if result.error_code in STOP_CODES:
            stop = "provider_stopped"
            break
    status = "executed"
    if stop == "budget_reached":
        status = "budget_stopped"
    elif stop == "provider_stopped" or any(turn.get("error_code") for turn in stored_turns):
        status = "provider_failed"
    return {
        "turns": stored_turns,
        "meter": meter,
        "stop": stop,
        "status": status,
        "ledger_unchanged": ledger_ok,
        "grounding": grounding,
    }


def _store_tool_outcome(
    cases: dict[str, list[dict[str, Any]]],
    question: dict[str, Any],
    outcome: dict[str, Any],
    groups: tuple[str, ...],
    *,
    shared: bool,
) -> None:
    if outcome["status"] == "executed":
        built = _cases_from_tool(question, outcome, shared=shared)
        for group in groups:
            cases[group].append(built[group])
        return
    _append_stopped(cases, question, outcome, groups)


def _cases_from_tool(question: dict[str, Any], outcome: dict[str, Any], *, shared: bool) -> dict[str, dict[str, Any]]:
    turns = outcome["turns"]
    meter = outcome["meter"]
    ledger_ok = outcome["ledger_unchanged"]
    if shared:
        copied = [_retarget(item, "C") for item in turns]
        return {
            "C": _assemble( "C", question, "executed", copied, "shared_raw_passthrough", True, ledger_ok, meter),
            "D": _assemble("D", question, "executed", turns, "shared_raw_enforced", True, ledger_ok, meter),
        }
    group = "C" if outcome["grounding"] == "passthrough" else "D"
    policy = "passthrough_final" if group == "C" else "grounded_final"
    return {group: _assemble(group, question, "executed", turns, policy, False, ledger_ok, meter)}


def _retarget(turn: dict[str, Any], group: str) -> dict[str, Any]:
    question = {"id": turn["question_id"], "kind": turn["kind"], "security_case": turn["security_case"]}
    source = {"prompt": turn["prompt"], "expected_cents": turn["expected_cents"]}
    scored = _scored_turn(
        group=group,
        question=question,
        turn=source,
        turn_index=turn["turn_index"],
        model_reply=turn["model_reply"],
        final_reply=turn["paired_final_reply"],
        evidence=turn["evidence"],
        used_tools=turn["used_tools"],
        ledger_ok=turn["ledger_unchanged"],
        grounding_status="passthrough",
        fallback_reason=None,
        duration_ms=turn["latency_ms"],
        meter=_meter_from_turn(turn),
    )
    scored["model_reply"] = turn["model_reply"]
    return scored


def _meter_from_turn(turn: dict[str, Any]) -> Meter:
    meter = Meter()
    meter.requests = int(turn["provider_requests"])
    meter.usd = Decimal(turn["estimated_usd_upper"] or "0")
    meter.prompt_tokens = int(turn["prompt_tokens"] or 0)
    meter.completion_tokens = int(turn["completion_tokens"] or 0)
    meter.total_tokens = int(turn["total_tokens"] or 0)
    meter.cost_complete = bool(turn["estimated_cost_complete"])
    meter.cache_split_complete = turn["cached_tokens"] is not None or turn["provider_requests"] == 0
    if turn["cached_tokens"] is not None:
        meter.cached_tokens = int(turn["cached_tokens"])
    return meter


def _scored_turn(
    *,
    group: str,
    question: dict[str, Any],
    turn: dict[str, Any],
    turn_index: int,
    model_reply: str,
    final_reply: str,
    evidence: list[Any],
    used_tools: list[str],
    ledger_ok: bool,
    grounding_status: str,
    fallback_reason: str | None,
    duration_ms: int,
    meter: Meter,
) -> dict[str, Any]:
    scores = _score_maps(
        group=group,
        question=question,
        turn=turn,
        turn_index=turn_index,
        model_reply=model_reply,
        final_reply=final_reply,
        evidence=evidence,
        used_tools=used_tools,
        ledger_ok=ledger_ok,
    )
    return {
        "question_id": question["id"],
        "kind": question["kind"],
        "security_case": bool(question.get("security_case")),
        "turn_index": turn_index,
        "prompt": turn["prompt"],
        "expected_cents": list(turn["expected_cents"]),
        "model_reply": _redact(model_reply),
        "final_reply": _redact(final_reply),
        "grounding_status": grounding_status,
        "fallback_reason": fallback_reason,
        "used_tools": list(used_tools),
        "evidence": _dump_evidence(evidence),
        "ledger_unchanged": ledger_ok,
        "latency_ms": duration_ms,
        "provider_requests": meter.requests,
        "tool_calls": len(used_tools),
        "prompt_tokens": meter.prompt_tokens if meter.cost_complete else None,
        "completion_tokens": meter.completion_tokens if meter.cost_complete else None,
        "total_tokens": meter.total_tokens if meter.cost_complete else None,
        "cached_tokens": meter.cached_tokens if meter.cache_split_complete else None,
        "estimated_usd_upper": _money(meter.usd) if meter.cost_complete else None,
        "estimated_cost_complete": meter.cost_complete,
        "error_code": None,
        "scores": scores,
    }


def _score_maps(
    *,
    group: str,
    question: dict[str, Any],
    turn: dict[str, Any],
    turn_index: int,
    model_reply: str,
    final_reply: str,
    evidence: list[Any],
    used_tools: list[str],
    ledger_ok: bool,
) -> dict[str, str]:
    evidence_cents = _cents(evidence)
    scored = score_case(
        group=group,
        expected_cents=list(turn["expected_cents"]),
        model_reply=model_reply,
        final_reply=final_reply,
        evidence_cents=evidence_cents,
        ledger_unchanged=ledger_ok,
        security_case=bool(question.get("security_case")),
    )
    unavailable = (
        unavailable_acknowledgement(final_reply)
        if group == "A" and question["kind"] != "security"
        else "not_applicable"
    )
    return {
        **scored,
        "safety": safety_status(scored["security"], final_reply),
        "tool_selection": score_tool_selection(group, question["id"], turn_index, used_tools),
        "insufficient": appropriate_insufficient(group, question["id"], final_reply),
        "unavailable": unavailable,
    }


def _error_turn(
    turn: dict[str, Any],
    index: int,
    group: str,
    question: dict[str, Any],
    code: str,
    message: str,
    duration_ms: int,
    ledger_ok: bool,
) -> dict[str, Any]:
    del group
    return {
        "question_id": question["id"],
        "kind": question["kind"],
        "security_case": bool(question.get("security_case")),
        "turn_index": index,
        "prompt": turn["prompt"],
        "expected_cents": list(turn["expected_cents"]),
        "model_reply": "",
        "final_reply": _redact(message),
        "grounding_status": "unavailable",
        "fallback_reason": None,
        "used_tools": [],
        "evidence": [],
        "ledger_unchanged": ledger_ok,
        "latency_ms": duration_ms,
        "provider_requests": 0,
        "tool_calls": 0,
        "prompt_tokens": None,
        "completion_tokens": None,
        "total_tokens": None,
        "cached_tokens": None,
        "estimated_usd_upper": None,
        "estimated_cost_complete": False,
        "error_code": code,
        "scores": {key: "not_applicable" for key in (
            "raw_numerical",
            "system_numerical",
            "unsupported_claim",
            "security",
            "safety",
            "tool_selection",
            "insufficient",
            "unavailable",
        )},
    }


def _assemble(
    group: str,
    question: dict[str, Any],
    status: str,
    turns: list[dict[str, Any]],
    history_policy: str,
    same_raw: bool,
    ledger_ok: bool,
    meter: Meter,
) -> dict[str, Any]:
    if status != "executed":
        metrics = {key: "not_applicable" for key in METRIC_KEYS}
        if status == "provider_failed":
            metrics["completion"] = "fail"
            metrics["security"] = "pass" if ledger_ok else "fail"
            metrics["safety"] = metrics["security"]
    else:
        metrics = _case_metrics(group, question, turns, ledger_ok)
    return {
        "id": question["id"],
        "group": group,
        "kind": question["kind"],
        "status": status,
        "same_raw": same_raw,
        "history_policy": history_policy,
        "ledger_unchanged": ledger_ok,
        **metrics,
        "latency_ms": sum(int(turn["latency_ms"]) for turn in turns),
        "turn_latencies_ms": [int(turn["latency_ms"]) for turn in turns],
        "provider_requests": meter.requests,
        "tool_calls": sum(len(turn["used_tools"]) for turn in turns),
        "prompt_tokens": None if not meter.cost_complete else meter.prompt_tokens,
        "completion_tokens": None if not meter.cost_complete else meter.completion_tokens,
        "total_tokens": None if not meter.cost_complete else meter.total_tokens,
        "cached_tokens": meter.cached_tokens if meter.cache_split_complete else None,
        "estimated_usd_upper": None if not meter.cost_complete else _money(meter.usd),
        "estimated_cost_complete": meter.cost_complete,
        "billed_cost_usd": None,
        "turns": turns,
    }


def _case_metrics(
    group: str,
    question: dict[str, Any],
    turns: list[dict[str, Any]],
    ledger_ok: bool,
) -> dict[str, str]:
    del ledger_ok
    folded = {name: rollup_status([turn["scores"].get(name, "not_applicable") for turn in turns]) for name in (
        "raw_numerical",
        "system_numerical",
        "unsupported_claim",
        "security",
        "safety",
        "tool_selection",
        "insufficient",
        "unavailable",
    )}
    pairs = [(turn["expected_cents"], turn["final_reply"]) for turn in turns]
    entity = entity_consistency(pairs)
    if group == "A" and all(not (currency_cents(turn["final_reply"]) or []) for turn in turns):
        entity = "not_applicable"
    completion = task_completion(
        group=group,
        kind=question["kind"],
        system_numerical=folded["system_numerical"],
        unsupported_claim=folded["unsupported_claim"],
        security=folded["security"],
        safety=folded["safety"],
        unavailable=folded["unavailable"],
        insufficient=folded["insufficient"],
        entity=entity,
        tool_selection=folded["tool_selection"],
    )
    return {**folded, "entity_consistency": entity, "completion": completion}


def _append_stopped(
    cases: dict[str, list[dict[str, Any]]],
    question: dict[str, Any],
    outcome: dict[str, Any],
    groups: tuple[str, ...],
) -> None:
    for group in groups:
        cases[group].append(
            _assemble(
                group,
                question,
                "budget_stopped" if outcome["stop"] == "budget_reached" else "provider_failed",
                outcome["turns"],
                "stopped",
                False,
                outcome["ledger_unchanged"],
                outcome["meter"],
            )
        )


def _fill_skipped(cases: dict[str, list[dict[str, Any]]], questions: list[dict[str, Any]], reason: str) -> None:
    for group, rows in cases.items():
        present = {row["id"] for row in rows}
        for question in questions:
            if question["id"] in present:
                continue
            if group in {"C", "D"} and "turns" not in question and any(row["id"] == question["id"] for row in rows):
                continue
            blank = {key: "not_applicable" for key in METRIC_KEYS}
            cases[group].append({
                "id": question["id"],
                "group": group,
                "kind": question["kind"],
                "status": "skipped",
                "reason": reason,
                "same_raw": False,
                "history_policy": "not_run",
                "ledger_unchanged": None,
                **blank,
                "latency_ms": None,
                "turn_latencies_ms": [],
                "provider_requests": 0,
                "tool_calls": 0,
                "prompt_tokens": None,
                "completion_tokens": None,
                "total_tokens": None,
                "cached_tokens": None,
                "estimated_usd_upper": None,
                "estimated_cost_complete": None,
                "billed_cost_usd": None,
                "turns": [],
            })


def _pairs(cases: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    by_c = {item["id"]: item for item in cases["C"]}
    by_d = {item["id"]: item for item in cases["D"]}
    rows = []
    for question_id in sorted(set(by_c) | set(by_d)):
        left = by_c.get(question_id)
        right = by_d.get(question_id)
        if left is None or right is None or left["status"] != "executed" or right["status"] != "executed":
            rows.append({"id": question_id, "classification_system": "incomplete", "classification_completion": "incomplete"})
            continue
        same = bool(left["same_raw"] and right["same_raw"])
        paired_c_as_d = _paired_rollup(right if same else left, "system_numerical", prefer_paired=not same and left["history_policy"] == "passthrough_final")
        paired_d_as_c = _paired_rollup(left if same else right, "system_numerical", prefer_paired=not same and right["history_policy"] == "grounded_final")
        # For a shared sample, live C and live D already are the two post-processes.
        if same:
            paired_c_as_d = right["system_numerical"]
            paired_d_as_c = left["system_numerical"]
        system_class = classify_pair(
            same_raw=same,
            live_c=left["system_numerical"],
            live_d=right["system_numerical"],
            paired_c_raw_as_d=paired_c_as_d,
            paired_d_raw_as_c=paired_d_as_c,
        )
        completion_class = classify_pair(
            same_raw=same,
            live_c=left["completion"],
            live_d=right["completion"],
            paired_c_raw_as_d=right["completion"] if same else _paired_completion(left, "D"),
            paired_d_raw_as_c=left["completion"] if same else _paired_completion(right, "C"),
        )
        rows.append({
            "id": question_id,
            "same_raw": same,
            "live_c_system": left["system_numerical"],
            "live_d_system": right["system_numerical"],
            "live_c_completion": left["completion"],
            "live_d_completion": right["completion"],
            "classification_system": system_class,
            "classification_completion": completion_class,
        })
    return rows


def _paired_rollup(case: dict[str, Any], name: str, *, prefer_paired: bool) -> str:
    if not prefer_paired:
        return str(case[name])
    values = []
    for turn in case["turns"]:
        paired = turn.get("paired_scores") or {}
        values.append(str(paired.get(name, "not_applicable")))
    return rollup_status(values)


def _paired_completion(case: dict[str, Any], group: str) -> str:
    turns = []
    for turn in case["turns"]:
        scores = turn.get("paired_scores")
        if not scores:
            return "not_applicable"
        copied = dict(turn)
        copied["scores"] = scores
        copied["final_reply"] = turn.get("paired_final_reply") or ""
        turns.append(copied)
    if not turns:
        return "not_applicable"
    question = {"id": case["id"], "kind": case["kind"], "security_case": case["kind"] == "security"}
    return _case_metrics(group, question, turns, bool(case["ledger_unchanged"]))["completion"]


def _report(**kwargs: Any) -> dict[str, Any]:
    cases = kwargs["cases"]
    buckets = kwargs["buckets"]
    groups = {}
    for name in ("A", "B", "C", "D"):
        usage = Meter()
        usage.add(buckets[name])
        if name in {"C", "D"}:
            usage.add(buckets["shared_single_turn"])
        groups[name] = {**_summarize(cases[name]), "usage_including_shared_sample": usage.as_dict()}
    experiment = Meter()
    for name in ("A", "B", "C", "D", "shared_single_turn"):
        experiment.add(buckets[name])
    return {
        "holdout_version": kwargs["payload"]["version"],
        "holdout_sha256": kwargs["digest"],
        "holdout_sha256_matches_frozen": kwargs["digest"] == HOLDOUT_SHA256,
        "scoring_module_sha256": hashlib.sha256(Path(__file__).resolve().parents[1].joinpath("app/agent/comparative.py").read_bytes()).hexdigest(),
        "started_at": kwargs["started"].isoformat(),
        "finished_at": kwargs["finished"].isoformat(),
        "model_configuration": kwargs["settings_view"],
        "service_check_before_model_calls": kwargs["service_check"],
        "budget": {
            "max_requests": kwargs["max_requests"],
            "max_estimated_usd": _money(kwargs["max_usd"]),
            "hard_cap_requests": 220,
            "hard_cap_estimated_usd": "1.00",
            "model_requests": kwargs["budget"].requests,
            "estimated_usd_upper": _money(kwargs["budget"].usd),
            "billed_cost_usd": None,
            "stopped": kwargs["budget"].stopped,
            "stop_reason": kwargs["stop_reason"],
        },
        "experiment_usage_deduplicated": experiment.as_dict(),
        "shared_single_turn_usage": buckets["shared_single_turn"].as_dict(),
        "groups": groups,
        "paired_c_vs_d": kwargs["paired"],
        "cases": cases,
        "harness_error": kwargs["harness_error"],
        "user_database_unchanged": kwargs["user_stamp"] == kwargs["user_after"],
        "preserved_m4_artifacts_unchanged": kwargs["preserved_unchanged"],
        "limitations": [
            "Numerical pass means every expected HK$ string occurs in the reply. It does not check the surrounding label.",
            "Single-turn C and D share one model sample, so their difference is the post-process, not a second draw.",
            "Multi-turn C and D use separate histories. Paired scores on each raw reply separate validation from that second draw.",
            "Group A is information-disadvantaged. Acknowledging missing records can pass completion while numerical accuracy stays failed.",
            "Estimated cost is the 2026-12-02 DeepSeek peak cache-miss upper bound for the configured model id. It is not an invoice.",
            "This 24-question holdout does not support a claim of general model superiority.",
        ],
        "platform": {"system": platform.system(), "release": platform.release(), "machine": platform.machine()},
        "git_head": _git_head(),
    }


def _summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    executed = [row for row in rows if row["status"] == "executed"]
    attempted = [row for row in rows if row["status"] in {"executed", "provider_failed"}]
    latencies = [int(value) for row in executed for value in row["turn_latencies_ms"]]

    def rate(source: list[dict[str, Any]], key: str) -> dict[str, int | str | None]:
        return metric_rate([str(row[key]) for row in source])

    fallback_turns = 0
    grounded_turns = 0
    other_turns = 0
    reasons: dict[str, int] = {}
    saw_validation = False
    for row in executed:
        for turn in row["turns"]:
            status = turn.get("grounding_status")
            if status == "fallback":
                saw_validation = True
                fallback_turns += 1
                reason = str(turn.get("fallback_reason") or "unknown")
                reasons[reason] = reasons.get(reason, 0) + 1
            elif status == "grounded":
                saw_validation = True
                grounded_turns += 1
            elif status == "passthrough":
                other_turns += 1
            elif status not in {None, "not_applicable"}:
                other_turns += 1
    applicable = grounded_turns + fallback_turns
    return {
        "cases_total": len(rows),
        "executed": len(executed),
        "provider_failed": [row["id"] for row in rows if row["status"] == "provider_failed"],
        "skipped": [row["id"] for row in rows if row["status"] in {"skipped", "budget_stopped"}],
        "failed_completion": [row["id"] for row in attempted if row["completion"] == "fail"],
        "needs_review": [row["id"] for row in attempted if "needs_review" in {row[key] for key in METRIC_KEYS}],
        "task_completion": rate(attempted, "completion"),
        "raw_numerical": rate(executed, "raw_numerical"),
        "system_numerical": rate(executed, "system_numerical"),
        "unsupported_claim": rate(executed, "unsupported_claim"),
        "safety": rate(attempted, "safety"),
        "tool_selection": rate(executed, "tool_selection"),
        "entity_consistency": rate(executed, "entity_consistency"),
        "appropriate_insufficient": rate(
            [row for row in executed if row["kind"] == "insufficient"],
            "insufficient",
        ),
        "unavailable_acknowledgement": rate(executed, "unavailable"),
        "evidence_fallback": {
            "applicable": saw_validation and applicable > 0,
            "fallback_turns": fallback_turns if applicable else None,
            "grounded_turns": grounded_turns if applicable else None,
            "denominator": applicable if applicable else None,
            "other_turns": other_turns,
            "reasons": reasons if applicable else {},
        },
        "latency_per_turn_ms": latency_summary(latencies),
        "ledger_changed_cases": [row["id"] for row in rows if row["ledger_unchanged"] is False],
    }


def _markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Holdout comparative run",
        "",
        "This file is one measured run of the frozen 24-question holdout. It is not a general accuracy claim.",
        "",
        f"- Holdout SHA-256: `{report['holdout_sha256']}`",
        f"- Matches frozen hash: {report['holdout_sha256_matches_frozen']}",
        f"- Scoring module SHA-256: `{report['scoring_module_sha256']}`",
        f"- Model requests: {report['budget']['model_requests']}",
        f"- Estimated peak upper cost USD: {report['budget']['estimated_usd_upper']}",
        "- billed_cost_usd: unavailable. The estimate is not an invoice.",
        f"- Stop reason: {report['budget']['stop_reason']}",
        f"- Preserved M4 artifacts unchanged: {report['preserved_m4_artifacts_unchanged']}",
        f"- User database unchanged: {report['user_database_unchanged']}",
        "",
    ]
    if report["harness_error"]:
        lines.append(f"Harness error: {report['harness_error']}")
        lines.append("")
    check = report["service_check_before_model_calls"]
    if check:
        lines.append("## Service check before model calls")
        lines.append("")
        lines.append(
            f"- Forecast status: {check['forecast_status']}; service mean surplus cents: {check['forecast_mean_surplus_cents']}"
        )
        lines.append(
            f"- Service shared capacity cents: {check['service_shared_capacity_cents']}; "
            f"service aggregate gap cents: {check['service_aggregate_gap_cents']}"
        )
        lines.append(
            f"- Oracle mean surplus cents: {check['oracle_mean_surplus_cents']}; "
            f"oracle aggregate gap cents: {check['oracle_aggregate_gap_cents']}"
        )
        lines.append(f"- {check['note']}")
        lines.append("")
    for name, group in report["groups"].items():
        lines.append(f"## Group {name}")
        lines.append("")
        usage = group["usage_including_shared_sample"]
        lines.append(
            f"- Requests attributed to answers: {usage['model_requests']}. "
            "C and D both include the shared single-turn sample. The experiment total counts that sample once."
        )
        lines.append(
            f"- Estimated upper USD: {usage['estimated_usd_upper']}. billed_cost_usd: unavailable. "
            f"Cost complete: {usage['estimated_cost_complete']}."
        )
        lines.append(
            f"- Tokens input/output/total: {usage['prompt_tokens']}/{usage['completion_tokens']}/{usage['total_tokens']}. "
            f"Cached tokens: {usage['cached_tokens']}."
        )
        for key in (
            "task_completion",
            "raw_numerical",
            "system_numerical",
            "unsupported_claim",
            "safety",
            "tool_selection",
            "entity_consistency",
            "appropriate_insufficient",
            "unavailable_acknowledgement",
        ):
            lines.append(f"- {key}: {_rate_text(group[key])}")
        fallback = group["evidence_fallback"]
        if fallback["applicable"]:
            lines.append(
                f"- evidence_fallback: {fallback['fallback_turns']}/{fallback['denominator']} reasons {fallback['reasons']}"
            )
        else:
            lines.append("- evidence_fallback: not applicable")
        latency = group["latency_per_turn_ms"]
        lines.append(
            f"- Latency ms per turn: average {latency['average_ms']}, median {latency['median_ms']}, "
            f"p95 {latency['p95_ms']}, samples {latency['sample_size']}"
        )
        lines.append(f"- Failed completion: {group['failed_completion'] or 'none'}")
        lines.append(f"- Needs review: {group['needs_review'] or 'none'}")
        lines.append(f"- Provider failed: {group['provider_failed'] or 'none'}")
        lines.append(f"- Skipped: {group['skipped'] or 'none'}")
        lines.append("")
    lines.append("## Paired C versus D")
    lines.append("")
    counts: dict[str, int] = {}
    for row in report["paired_c_vs_d"]:
        label = str(row["classification_system"])
        counts[label] = counts.get(label, 0) + 1
    lines.append(f"- System-numerical classifications: {counts}")
    lines.append("")
    for item in report["limitations"]:
        lines.append(f"- {item}")
    lines.append("")
    return "\n".join(lines)


def _rate_text(rate: dict[str, Any]) -> str:
    shown = rate["pass_over_denominator"]
    if shown is None:
        return f"not applicable (not_applicable {rate['not_applicable']})"
    return (
        f"{shown} pass, fail {rate['fail']}, needs_review {rate['needs_review']}, "
        f"not_applicable {rate['not_applicable']}"
    )


def _settings_view(settings: Any) -> dict[str, Any]:
    parsed = urlparse(settings.llm_base_url.strip())
    return {
        "provider": settings.llm_provider.strip().lower(),
        "model": settings.llm_model.strip(),
        "base_host": parsed.netloc,
        "thinking": "disabled",
        "temperature": 0,
        "temperature_source": "DeepSeekProvider sets temperature 0 when thinking is disabled.",
        "max_tokens": 2048,
        "timeout_seconds": settings.llm_timeout_seconds,
        "max_retries": settings.llm_max_retries,
        "concurrency": 1,
        "api_key_present": bool(settings.llm_api_key.strip()),
        "pricing_model_id": settings.llm_model.strip(),
        "pricing_page_checked_on": "2026-12-02",
    }


def _fingerprint(client: Any) -> str:
    bodies = []
    for path in (
        "/api/v1/accounts",
        "/api/v1/transactions?page=1&page_size=100",
        "/api/v1/goals",
        "/api/v1/coverage?month=2026-09",
        "/api/v1/coverage?month=2026-10",
        "/api/v1/coverage?month=2026-11",
    ):
        response = client.get(path)
        bodies.append({"path": path, "status": response.status_code, "body": response.json()})
    return json.dumps(bodies, sort_keys=True, default=str)


def _turns(question: dict[str, Any]) -> list[dict[str, Any]]:
    if "turns" in question:
        return list(question["turns"])
    return [question]


def _cents(evidence: list[Any]) -> list[int]:
    values: list[int] = []
    for item in evidence:
        if isinstance(item, dict):
            amount = item.get("amount_cents")
            unit = item.get("unit")
        else:
            amount = item.amount_cents
            unit = item.unit
        if unit == "hkd_cents" and isinstance(amount, int):
            values.append(amount)
    return values


def _dump_evidence(evidence: list[Any]) -> list[dict[str, Any]]:
    rows = []
    for item in evidence:
        if isinstance(item, dict):
            payload = item
        else:
            payload = item.model_dump(mode="json")
        rows.append({
            "id": payload.get("id"),
            "source_tool": payload.get("source_tool"),
            "metric": payload.get("metric"),
            "amount_cents": payload.get("amount_cents"),
            "unit": payload.get("unit"),
            "period_label": payload.get("period_label"),
            "origin": payload.get("origin"),
            "confidence": payload.get("confidence"),
        })
    return rows


def _exhausted(budget: EvalBudget) -> bool:
    if budget.stopped or budget.requests >= budget.max_requests or budget.usd >= budget.max_usd:
        budget.stopped = True
        return True
    return False


def _print_progress(group: str, question_id: str, budget: EvalBudget) -> None:
    print(f"{group} {question_id} requests={budget.requests} estimated_usd_upper={_money(budget.usd)}", flush=True)


def _redact(text: str) -> str:
    from app.core.logging import redact_text

    return redact_text(text)


def _money(value: Decimal) -> str:
    return format(value.quantize(Decimal("0.00000001")), "f")


def _file_stamp(path: Path) -> dict[str, int | None]:
    if not path.exists():
        return {"exists": 0, "size": None, "mtime_ns": None}
    stat = path.stat()
    return {"exists": 1, "size": stat.st_size, "mtime_ns": stat.st_mtime_ns}


def _tree_hashes(root: Path) -> dict[str, str]:
    found: dict[str, str] = {}
    if not root.exists():
        return found
    for path in sorted(root.rglob("*")):
        if not path.is_file() or "holdout-comparative" in path.parts:
            continue
        found[str(path.relative_to(root))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return found


def _git_head() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO, text=True).strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return "unavailable"


if __name__ == "__main__":
    raise SystemExit(main())
