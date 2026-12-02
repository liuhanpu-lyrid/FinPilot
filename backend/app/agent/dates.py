import json
import re
from datetime import date, timedelta

from app.utils.dates import month_key, month_of, months_ending, next_month, previous_month


def relative_periods(today: date) -> dict[str, object]:
    """Hong Kong calendar periods the model may copy. The server does not rewrite tool dates."""
    this_month = month_of(today)
    tomorrow = today + timedelta(days=1)
    last_month = previous_month(this_month)
    window = months_ending(previous_month(this_month), 3)
    return {
        "today": today.isoformat(),
        "timezone": "Asia/Hong_Kong",
        "this_month": {
            "start": this_month.isoformat(),
            "end_exclusive": tomorrow.isoformat(),
            "partial": True,
        },
        "last_month": {
            "start": last_month.isoformat(),
            "end_exclusive": this_month.isoformat(),
            "partial": False,
        },
        "last_three_complete_months": {
            "start": window[0].isoformat(),
            "end_exclusive": next_month(window[-1]).isoformat(),
            "months": [month_key(month) for month in window],
            "partial": False,
        },
    }


def periods_json(today: date) -> str:
    return json.dumps(relative_periods(today), separators=(",", ":"))


def allowed_context_dates(today: date) -> set[date]:
    """Dates the system prompt may mention. Tool periods are added by grounding."""
    return {date.fromisoformat(match) for match in re.findall(r"\d{4}-\d{2}-\d{2}", periods_json(today))}
