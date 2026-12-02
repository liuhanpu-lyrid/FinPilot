"""Diagnose the configured model provider without printing secrets.

Exit 0 when every stage passes, 1 when a stage fails, and 2 when no API key is configured.
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.agent.deepseek import DeepSeekProvider  # noqa: E402
from app.agent.diagnostics import (  # noqa: E402
    PROTOCOL,
    completion_report,
    configuration_report,
    network_report,
    round_trip_report,
    tool_call_report,
)
from app.agent.orchestrator import run_turn  # noqa: E402
from app.agent.registry import execute_tool  # noqa: E402
from app.core.clock import get_clock  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.database import get_session_factory, reset_engine  # noqa: E402
from app.core.logging import redact_text  # noqa: E402

REPORT_PATH = BACKEND / "data" / "provider_diagnostic.json"


def main() -> int:
    settings = get_settings()
    configuration = configuration_report(settings)
    report: dict[str, object] = {"protocol": PROTOCOL, "configuration": configuration, "stages": []}
    if configuration["status"] != "pass":
        _write(report, failing_stage="configuration")
        print("BLOCKER: FINPILOT_LLM_API_KEY is not configured. Provider diagnostics were not sent.")
        return 2
    network = network_report(settings.llm_base_url)
    report["network"] = network
    _print_stage(network)
    if network["status"] != "pass":
        _write(report, failing_stage="network")
        print(f"FAIL network {network['exception_type']} {network['detail']}")
        return 1
    provider = DeepSeekProvider(
        base_url=settings.llm_base_url.strip(),
        api_key=settings.llm_api_key.strip(),
        model=settings.llm_model.strip(),
        thinking_enabled=settings.thinking_enabled,
    )
    timeout = float(settings.llm_timeout_seconds)
    completion = completion_report(provider, timeout)
    _print_stage(completion)
    tool_call, first = tool_call_report(provider, timeout)
    _print_stage(tool_call)
    round_trip = round_trip_report(provider, timeout, first)
    _print_stage(round_trip)
    agent = _agent_stage(provider, timeout, settings.llm_model.strip())
    _print_stage(agent)
    report["stages"] = [completion, tool_call, round_trip, agent]
    failing = next(
        (item.get("stage") or item.get("detail") for item in report["stages"] if item.get("status") != "pass"),
        None,
    )
    _write(report, failing_stage=None if failing is None else str(failing))
    return 0 if failing is None else 1


def _print_stage(item: dict[str, object]) -> None:
    print(
        f"{item.get('status')} http={item.get('http_status')} "
        f"exc={item.get('exception_type')} detail={item.get('detail')} latency_ms={item.get('latency_ms')}"
    )


def _agent_stage(provider: DeepSeekProvider, timeout: float, model: str) -> dict[str, object]:
    from fastapi.testclient import TestClient

    from app.main import create_app
    from tests.agent_support import counts

    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="finpilot-provider-") as directory:
        database = Path(directory) / "diagnostic.db"
        import os

        os.environ["FINPILOT_DATABASE_URL"] = f"sqlite:///{database}"
        os.environ["FINPILOT_ENV"] = "test"
        os.environ["FINPILOT_ALLOWED_HOSTS"] = "localhost,127.0.0.1,testserver"
        os.environ["FINPILOT_FIXED_TODAY"] = "2026-12-02"
        get_settings.cache_clear()
        reset_engine()
        from alembic import command
        from alembic.config import Config

        command.upgrade(Config(str(BACKEND / "alembic.ini")), "head")
        try:
            with TestClient(create_app()) as client:
                created = client.post(
                    "/api/v1/accounts",
                    json={
                        "name": "Diagnostic",
                        "type": "cash",
                        "opening_balance_cents": 12345,
                        "opening_balance_date": "2026-07-31",
                    },
                )
                assert created.status_code == 201, created.text
                before = counts()

                def runner(name: str, arguments: str, evidence_start: int):
                    tool_session = get_session_factory()()
                    try:
                        return execute_tool(
                            name,
                            arguments,
                            session=tool_session,
                            clock=get_clock(),
                            provider_tool_call_id="",
                            evidence_start=evidence_start,
                        )
                    finally:
                        tool_session.rollback()
                        tool_session.close()

                result = run_turn(
                    provider=provider,
                    runner=runner,
                    clock=get_clock(),
                    history=[],
                    user_message="What is my current tracked balance? Use a tool.",
                    provider_name="deepseek",
                    model=model,
                    thinking_enabled=False,
                    timeout_seconds=timeout,
                    max_retries=0,
                )
                matched = any(
                    item.metric == "tracked_balance_cents" and item.amount_cents == 12345 for item in result.evidence
                )
                unchanged = counts() == before
        finally:
            reset_engine()
            get_settings.cache_clear()
    status = "pass" if matched and unchanged and not result.provider_failed else "fail"
    if result.provider_failed:
        detail = result.error_code or "provider_failed"
    elif not unchanged:
        detail = "ledger_changed"
    elif not matched:
        detail = "model_did_not_return_the_fixture_balance"
    else:
        detail = "agent_tool_result_matched"
    return {
        "stage": "finpilot_agent",
        "status": status,
        "latency_ms": int((time.perf_counter() - started) * 1000),
        "http_status": None,
        "exception_type": None,
        "error_code": result.error_code,
        "detail": detail,
        "provider_requests": result.provider_request_count,
        "tool_calls": result.tool_call_count,
        "grounding_status": result.grounding_status,
        "reply_excerpt": redact_text(result.reply)[:180],
    }


def _write(report: dict[str, object], *, failing_stage: str | None) -> None:
    report["failing_stage"] = failing_stage
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2))
    print(f"Wrote {REPORT_PATH}")


if __name__ == "__main__":
    sys.exit(main())
