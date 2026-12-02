from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATABASE_PATH = REPO_ROOT / "backend" / "data" / "finpilot.db"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="FINPILOT_",
        env_file=REPO_ROOT / ".env",
        extra="ignore",
    )

    database_url: str = f"sqlite:///{DEFAULT_DATABASE_PATH}"
    cors_origins: str = "http://127.0.0.1:5173,http://localhost:5173"
    allowed_hosts: str = "localhost,127.0.0.1"
    llm_provider: str = "deepseek"
    llm_base_url: str = "https://api.deepseek.com"
    llm_api_key: str = ""
    llm_model: str = "deepseek-flash"
    llm_timeout_seconds: int = Field(default=30, ge=5, le=60)
    llm_max_retries: int = Field(default=1, ge=0, le=1)
    llm_thinking: Literal["disabled", "enabled"] = "disabled"
    llm_browser_delay_ms: int = Field(default=0, ge=0, le=5_000)
    llm_stub_mode: str = "connect"
    fixed_today: str = ""
    env: str = "local"

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def allowed_host_list(self) -> list[str]:
        hosts = [item.strip() for item in self.allowed_hosts.split(",") if item.strip()]
        if self.env == "test" and "testserver" not in hosts:
            hosts.append("testserver")
        return hosts

    @property
    def model_configured(self) -> bool:
        return bool(self.llm_base_url.strip() and self.llm_api_key.strip() and self.llm_model.strip())

    @property
    def thinking_enabled(self) -> bool:
        return self.llm_thinking == "enabled"

    def llm_availability(self) -> Literal["not_configured", "configured"]:
        provider = self.llm_provider.strip().lower()
        if provider in {"mock", "stub", "browser"}:
            if self.env != "test":
                return "not_configured"
            return "configured"
        if self.model_configured:
            return "configured"
        return "not_configured"


@lru_cache
def get_settings() -> Settings:
    return Settings()
