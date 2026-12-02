from app.agent.browser_provider import BrowserProvider
from app.agent.deepseek import DeepSeekProvider
from app.agent.mock_provider import MockProvider, StubProvider
from app.agent.provider import LlmProvider
from app.core.config import Settings, get_settings

_override: LlmProvider | None = None


def set_provider_override(provider: LlmProvider | None) -> None:
    global _override
    _override = provider


def current_provider() -> LlmProvider | None:
    settings = get_settings()
    if _override is not None and settings.env == "test":
        return _override
    return provider_for_settings(settings)


def provider_for_settings(settings: Settings) -> LlmProvider | None:
    if settings.llm_availability() != "configured":
        return None
    provider_name = settings.llm_provider.strip().lower()
    if provider_name == "mock":
        return MockProvider([])
    if provider_name == "stub":
        return StubProvider(settings.llm_stub_mode.strip() or "connect")
    if provider_name == "browser":
        return BrowserProvider(delay_ms=settings.llm_browser_delay_ms)
    return DeepSeekProvider(
        base_url=settings.llm_base_url.strip(),
        api_key=settings.llm_api_key.strip(),
        model=settings.llm_model.strip(),
        thinking_enabled=settings.thinking_enabled,
    )
