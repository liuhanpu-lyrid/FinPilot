from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

HONG_KONG = ZoneInfo("Asia/Hong_Kong")


class Clock:
    def now_utc(self) -> datetime:
        return datetime.now(timezone.utc)

    def today_hk(self) -> date:
        return self.now_utc().astimezone(HONG_KONG).date()


class FixedClock(Clock):
    def __init__(self, moment: datetime) -> None:
        if moment.tzinfo is None:
            raise ValueError("clock moment must be timezone-aware")
        self._moment = moment

    def now_utc(self) -> datetime:
        return self._moment.astimezone(timezone.utc)


_clock: Clock = Clock()


def get_clock() -> Clock:
    return _clock


def set_clock(clock: Clock) -> None:
    global _clock
    _clock = clock
