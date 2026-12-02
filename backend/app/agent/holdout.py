"""Independent arithmetic for the frozen holdout ledger.

These formulas are the frozen oracle for holdout_v1. They do not call the financial services.
"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from math import ceil
from typing import Any


def derive(spec: dict[str, Any]) -> dict[str, int]:
    months = spec["months"]
    if not isinstance(months, list) or not months:
        raise ValueError("holdout ledger needs at least one month")
    income = [_cents(month["income_cents"]) for month in months]
    expense = [_cents(month["expense_cents"]) for month in months]
    surpluses = [left - right for left, right in zip(income, expense, strict=True)]
    opening = _cents(spec["opening_balance_cents"])
    goals = spec["goals"]
    if not isinstance(goals, list):
        raise ValueError("holdout goals must be a list")
    requirements = [ceil(_cents(goal["target_cents"]) / _cents(goal["duration_months"])) for goal in goals]
    combined = sum(requirements)
    capacity = int(
        (sum((Decimal(item) for item in surpluses), Decimal(0)) / len(surpluses)).quantize(
            Decimal("1"),
            rounding=ROUND_HALF_UP,
        )
    )
    return {
        "tracked_balance_cents": opening + sum(surpluses),
        "latest_income_cents": income[-1],
        "latest_expense_cents": expense[-1],
        "latest_surplus_cents": surpluses[-1],
        "mean_surplus_cents": capacity,
        "combined_required_cents": combined,
        "aggregate_gap_cents": max(0, combined - capacity),
        **{f"goal_{index}_required_cents": amount for index, amount in enumerate(requirements, start=1)},
        **{f"goal_{index}_target_cents": _cents(goal["target_cents"]) for index, goal in enumerate(goals, start=1)},
    }


def _cents(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("holdout money must be integer cents")
    return value
