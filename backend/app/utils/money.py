from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

MAX_CENTS = 99_999_999_999
MAX_AGGREGATE_CENTS = 9_223_372_036_854_775_807


class MoneyFormatError(ValueError):
    """Raised when a decimal money string is not an exact cent amount."""


def parse_decimal_to_cents(value: str) -> int:
    text = value.strip()
    if text.startswith("+"):
        text = text[1:]
    if not text or any(character in text for character in "eE,_$ "):
        raise MoneyFormatError("amount must be a signed decimal with at most two fractional digits")
    try:
        amount = Decimal(text)
    except InvalidOperation as exc:
        raise MoneyFormatError("amount must be a signed decimal with at most two fractional digits") from exc
    if not amount.is_finite():
        raise MoneyFormatError("amount must be a finite decimal")
    exponent = amount.as_tuple().exponent
    if isinstance(exponent, str) or exponent < -2:
        raise MoneyFormatError("amount must have at most two fractional digits")
    cents = int(amount * 100)
    if abs(cents) > MAX_CENTS:
        raise MoneyFormatError("amount exceeds the supported range")
    return cents


def ensure_aggregate(value: int) -> int:
    if abs(value) > MAX_AGGREGATE_CENTS:
        raise OverflowError("aggregate amount exceeds the supported range")
    return value


def ceil_div(numerator: int, denominator: int) -> int:
    if numerator < 0:
        raise ValueError("numerator must be zero or greater")
    if denominator <= 0:
        raise ValueError("denominator must be positive")
    return (numerator + denominator - 1) // denominator


def mean_cents(values: list[int]) -> int:
    if not values:
        raise ValueError("mean requires at least one value")
    total = sum(values)
    mean = (Decimal(total) / Decimal(len(values))).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return ensure_aggregate(int(mean))


def usage_percent_text(spent_cents: int, limit_cents: int) -> str:
    if limit_cents <= 0:
        raise ValueError("limit must be positive")
    percent = (Decimal(spent_cents) * Decimal(100) / Decimal(limit_cents)).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP,
    )
    return format(percent, "f")


def budget_status(spent_cents: int, limit_cents: int) -> str:
    if spent_cents > limit_cents:
        return "over_budget"
    if spent_cents == limit_cents:
        return "at_limit"
    if spent_cents * 100 >= limit_cents * 80:
        return "warning"
    return "normal"
