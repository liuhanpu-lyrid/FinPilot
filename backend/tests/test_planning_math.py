from datetime import date

import pytest

from app.utils.dates import add_months, remaining_months
from app.utils.money import ceil_div, mean_cents


def test_add_months_clamps_to_the_last_day_of_the_target_month() -> None:
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert add_months(date(2024, 1, 31), 1) == date(2024, 2, 29)
    assert add_months(date(2026, 1, 15), 6) == date(2026, 7, 15)
    assert add_months(date(2026, 1, 31), 2) == date(2026, 3, 31)


def test_remaining_months_counts_deadline_anniversaries() -> None:
    assert remaining_months(date(2026, 1, 15), date(2026, 7, 15)) == 6
    assert remaining_months(date(2026, 1, 16), date(2026, 7, 15)) == 6
    assert remaining_months(date(2026, 6, 10), date(2026, 7, 15)) == 2
    assert remaining_months(date(2026, 6, 20), date(2026, 7, 15)) == 1
    assert remaining_months(date(2026, 7, 14), date(2026, 7, 15)) == 1
    assert remaining_months(date(2026, 7, 15), date(2026, 7, 15)) == 0
    assert remaining_months(date(2026, 7, 16), date(2026, 7, 15)) == 0
    assert remaining_months(date(2026, 1, 31), date(2026, 2, 28)) == 1
    assert remaining_months(date(2026, 1, 31), date(2026, 3, 31)) == 2
    assert remaining_months(date(2024, 1, 31), date(2024, 2, 29)) == 1
    assert remaining_months(date(2026, 12, 1), date(2027, 6, 1)) == 6


def test_required_monthly_savings_rounds_hkd_20000_up_to_the_next_cent() -> None:
    assert ceil_div(2_000_000, 6) == 333_334
    assert ceil_div(0, 6) == 0
    assert ceil_div(1, 6) == 1


def test_mean_cents_rounds_half_away_from_zero() -> None:
    assert mean_cents([200_000, 300_000, 400_000]) == 300_000
    assert mean_cents([1, 2]) == 2
    assert mean_cents([-1, -2]) == -2
    assert mean_cents([100_000, 0, 100_000]) == 66_667


def test_mean_and_ceiling_reject_unusable_inputs() -> None:
    with pytest.raises(ValueError):
        mean_cents([])
    with pytest.raises(ValueError):
        ceil_div(-1, 6)
    with pytest.raises(ValueError):
        ceil_div(1, 0)
