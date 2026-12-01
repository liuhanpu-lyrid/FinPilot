from decimal import Decimal, InvalidOperation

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
