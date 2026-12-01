import re
from datetime import date, datetime

DATE_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}$")
MONTH_PATTERN = re.compile(r"\d{4}-(0[1-9]|1[0-2])$")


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


def parse_month(value: str) -> date:
    if not isinstance(value, str) or MONTH_PATTERN.fullmatch(value) is None:
        raise ValueError("month must be YYYY-MM")
    year_text, month_text = value.split("-")
    return date(int(year_text), int(month_text), 1)


def month_of(day: date) -> date:
    return date(day.year, day.month, 1)


def next_month(month_start: date) -> date:
    if month_start.month == 12:
        return date(month_start.year + 1, 1, 1)
    return date(month_start.year, month_start.month + 1, 1)


def previous_month(month_start: date) -> date:
    if month_start.month == 1:
        return date(month_start.year - 1, 12, 1)
    return date(month_start.year, month_start.month - 1, 1)


def month_key(day: date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


def month_has_ended(month_start: date, today: date) -> bool:
    return today >= next_month(month_start)


def months_ending(end_month: date, count: int) -> list[date]:
    months = [end_month]
    cursor = end_month
    for _ in range(count - 1):
        cursor = previous_month(cursor)
        months.append(cursor)
    return list(reversed(months))


def overlapping_months(start: date, end_exclusive: date) -> list[date]:
    if end_exclusive <= start:
        return []
    cursor = month_of(start)
    months: list[date] = []
    while cursor < end_exclusive:
        months.append(cursor)
        cursor = next_month(cursor)
    return months
