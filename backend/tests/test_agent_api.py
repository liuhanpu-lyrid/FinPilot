from fastapi.testclient import TestClient

from app.agent.factory import set_provider_override
from app.agent.mock_provider import StubProvider
from app.core.config import get_settings
from tests.agent_support import today


def test_status_and_settings_hide_the_key(client: TestClient, today: None) -> None:
    del today
    status = client.get("/api/v1/agent/status")
    assert status.status_code == 200, status.text
    body = status.json()
    assert body["availability"] == "not_configured"
    assert body["credentials_present"] is False
    assert body["provider"] == "deepseek"
    assert body["model"] == "deepseek-flash"
    assert "api_key" not in status.text
    settings = client.get("/api/v1/settings")
    assert settings.status_code == 200
    assert settings.json()["model_configured"] is False
    assert settings.json()["model_availability"] == "not_configured"
    assert "sk-" not in settings.text


def test_chat_without_key_returns_503_and_finance_still_works(client: TestClient, today: None) -> None:
    del today
    created = client.post("/api/v1/agent/sessions", json={})
    assert created.status_code == 201, created.text
    session_id = created.json()["id"]
    chat = client.post("/api/v1/agent/chat", json={"session_id": session_id, "message": "How much did I spend?"})
    assert chat.status_code == 503
    assert chat.json()["error"]["code"] == "PROVIDER_UNAVAILABLE"
    assert "trace_id" in chat.json()["error"]["details"]
    overview = client.get("/api/v1/dashboard/overview")
    assert overview.status_code == 200
    messages = client.get(f"/api/v1/agent/sessions/{session_id}/messages")
    assert messages.status_code == 200
    assert messages.json()["total"] == 2
    assistant = messages.json()["items"][1]
    assert assistant["status"] == "provider_unavailable"
    assert "tool results" not in assistant["content"].lower()
    assert assistant["reply"]["grounding_status"] == "unavailable"
    assert assistant["reply"]["evidence"] == []


def test_session_survives_a_new_process(client: TestClient, today: None) -> None:
    del today
    created = client.post("/api/v1/agent/sessions", json={"title": "Kept"})
    session_id = created.json()["id"]
    client.post("/api/v1/agent/chat", json={"session_id": session_id, "message": "Hello"})
    from app.main import create_app

    with TestClient(create_app()) as restarted:
        listed = restarted.get("/api/v1/agent/sessions")
        assert session_id in {item["id"] for item in listed.json()["items"]}
        messages = restarted.get(f"/api/v1/agent/sessions/{session_id}/messages")
        assert messages.json()["total"] == 2
        assert messages.json()["items"][0]["content"] == "Hello"


def test_provider_failure_does_not_leak_traceback(client: TestClient, today: None, monkeypatch) -> None:
    del today
    monkeypatch.setenv("FINPILOT_LLM_API_KEY", "sk-test-secret-value-do-not-leak")
    get_settings.cache_clear()
    set_provider_override(StubProvider("connect"))
    created = client.post("/api/v1/agent/sessions", json={})
    session_id = created.json()["id"]
    chat = client.post("/api/v1/agent/chat", json={"session_id": session_id, "message": "Hello"})
    assert chat.status_code == 503
    assert "Traceback" not in chat.text
    assert "sk-test-secret-value-do-not-leak" not in chat.text
    overview = client.get("/api/v1/dashboard/overview")
    assert overview.status_code == 200
    trace_id = chat.json()["error"]["details"]["trace_id"]
    trace = client.get(f"/api/v1/agent/traces/{trace_id}")
    assert trace.status_code == 200
    assert trace.json()["billed_cost_usd"] is None
    assert "sk-test-secret-value-do-not-leak" not in trace.text
    set_provider_override(None)
    get_settings.cache_clear()
