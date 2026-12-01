from datetime import date
from typing import Annotated

from pydantic import AfterValidator, BeforeValidator, Field

from app.utils.dates import ensure_not_datetime, parse_iso_date
from app.utils.money import MAX_CENTS


def strict_int(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("value must be an integer")
    return value


def reject_zero(value: int) -> int:
    if value == 0:
        raise ValueError("amount must be non-zero")
    return value


def strict_date(value: object) -> date:
    value = ensure_not_datetime(value)
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        return parse_iso_date(value)
    raise ValueError("date must be YYYY-MM-DD")


StrictInt = Annotated[int, BeforeValidator(strict_int)]
StrictDate = Annotated[date, BeforeValidator(strict_date)]
OpeningCents = Annotated[StrictInt, Field(ge=-MAX_CENTS, le=MAX_CENTS)]
NonZeroCents = Annotated[StrictInt, Field(ge=-MAX_CENTS, le=MAX_CENTS), AfterValidator(reject_zero)]
PositiveCents = Annotated[StrictInt, Field(gt=0, le=MAX_CENTS)]
NonNegativeCents = Annotated[StrictInt, Field(ge=0, le=MAX_CENTS)]
