from functools import lru_cache
from pathlib import Path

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
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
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
        return bool(self.llm_base_url and self.llm_api_key and self.llm_model)


@lru_cache
def get_settings() -> Settings:
    return Settings()
