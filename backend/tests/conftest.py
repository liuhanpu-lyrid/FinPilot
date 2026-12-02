from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.agent.factory import set_provider_override
from app.core.clock import Clock, set_clock
from app.core.config import get_settings
from app.core.database import reset_engine

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def upgrade_head() -> None:
    command.upgrade(Config(str(BACKEND_ROOT / "alembic.ini")), "head")


@pytest.fixture
def database_url(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    url = f"sqlite:///{tmp_path / 'test.db'}"
    monkeypatch.setenv("FINPILOT_DATABASE_URL", url)
    monkeypatch.setenv("FINPILOT_ENV", "test")
    monkeypatch.setenv("FINPILOT_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver")
    monkeypatch.setenv("FINPILOT_LLM_PROVIDER", "deepseek")
    monkeypatch.setenv("FINPILOT_LLM_BASE_URL", "https://api.deepseek.com")
    monkeypatch.setenv("FINPILOT_LLM_API_KEY", "")
    monkeypatch.setenv("FINPILOT_LLM_MODEL", "deepseek-flash")
    monkeypatch.setenv("FINPILOT_LLM_TIMEOUT_SECONDS", "30")
    monkeypatch.setenv("FINPILOT_LLM_MAX_RETRIES", "1")
    monkeypatch.setenv("FINPILOT_LLM_THINKING", "disabled")
    get_settings.cache_clear()
    reset_engine()
    set_provider_override(None)
    upgrade_head()
    yield url
    reset_engine()
    get_settings.cache_clear()
    set_provider_override(None)
    set_clock(Clock())


@pytest.fixture
def client(database_url: str) -> Iterator[TestClient]:
    del database_url
    from app.main import create_app

    with TestClient(create_app()) as test_client:
        yield test_client
