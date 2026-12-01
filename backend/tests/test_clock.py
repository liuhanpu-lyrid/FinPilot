from datetime import datetime, timezone

from app.core.clock import FixedClock


def test_fixed_clock_uses_hong_kong_date() -> None:
    clock = FixedClock(datetime(2026, 1, 1, 16, 30, tzinfo=timezone.utc))

    assert clock.today_hk().isoformat() == "2026-01-02"
    assert clock.now_utc() == datetime(2026, 1, 1, 16, 30, tzinfo=timezone.utc)
