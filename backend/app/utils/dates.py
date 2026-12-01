import re
from datetime import date, datetime

DATE_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}$")


def parse_iso_date(value: str) -> date:
    if not isinstance(value, str) or DATE_PATTERN.fullmatch(value) is None:
        raise ValueError("date must be YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("date must be YYYY-MM-DD") from exc


def ensure_not_datetime(value: object) -> object:
    if isinstance(value, datetime):
        raise ValueError("date must be YYYY-MM-DD")
    return value
