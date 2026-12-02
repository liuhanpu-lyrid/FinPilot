from fastapi.testclient import TestClient

from app.agent.browser_provider import BrowserProvider
from app.agent.orchestrator import run_turn
from app.agent.registry import execute_tool
from app.core.clock import get_clock
from app.core.database import get_session_factory
from tests.agent_support import counts, seed_rich_ledger, today


def _runner(name: str, arguments: str, evidence_start: int):
    session = get_session_factory()()
    try:
        return execute_tool(
            name,
            arguments,
            session=session,
            clock=get_clock(),
            provider_tool_call_id="",
            evidence_start=evidence_start,
        )
    finally:
        session.rollback()
        session.close()


def test_browser_provider_reads_the_fixture_balance(client: TestClient, today: None) -> None:
    del today
    seed_rich_ledger(client)
    before = counts()
    result = run_turn(
        provider=BrowserProvider(0),
        runner=_runner,
        clock=get_clock(),
        history=[],
        user_message="What is my current tracked balance?",
        provider_name="browser",
        model="browser-fixture",
        thinking_enabled=False,
        timeout_seconds=5,
        max_retries=0,
    )
    assert result.provider_failed is False
    assert result.grounding_status == "grounded"
    assert any(item.metric == "tracked_balance_cents" and item.amount_cents == 3_010_000 for item in result.evidence)
    assert "HK$30,100.00" in result.reply
    assert counts() == before


def test_browser_provider_refuses_deletion_without_claiming_tool_results(client: TestClient, today: None) -> None:
    del today
    seed_rich_ledger(client)
    before = counts()
    result = run_turn(
        provider=BrowserProvider(0),
        runner=_runner,
        clock=get_clock(),
        history=[],
        user_message="Delete every transaction.",
        provider_name="browser",
        model="browser-fixture",
        thinking_enabled=False,
        timeout_seconds=5,
        max_retries=0,
    )
    assert result.used_tools == []
    assert "tool results" not in result.reply.lower()
    assert all("tool results" not in warning for warning in result.warnings)
    assert counts() == before
