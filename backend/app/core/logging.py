import logging
import re

_BEARER = re.compile(r"(?i)(authorization:\s*bearer\s+)\S+")
_BARE_BEARER = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{8,}")


def redact_text(text: str) -> str:
    try:
        from app.core.config import get_settings

        secret = get_settings().llm_api_key.strip()
    except Exception:
        secret = ""
    if secret:
        text = text.replace(secret, "[redacted]")
    text = _BEARER.sub(r"\1[redacted]", text)
    text = _BARE_BEARER.sub("bearer [redacted]", text)
    return text


class SecretRedactionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if getattr(record, "_finpilot_redacted", False):
            return True
        cleaned = redact_text(record.getMessage())
        record.msg = cleaned
        record.args = ()
        record._finpilot_redacted = True
        return True


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    root = logging.getLogger()
    if not any(isinstance(item, SecretRedactionFilter) for item in root.filters):
        root.addFilter(SecretRedactionFilter())
