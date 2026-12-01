import pytest

from app.utils.money import MoneyFormatError, parse_decimal_to_cents


def test_ut01_decimal_csv_amount_becomes_cents() -> None:
    assert parse_decimal_to_cents("-320.50") == -32050
    assert parse_decimal_to_cents("15000.00") == 1500000


@pytest.mark.parametrize(
    "value",
    ["1.234", "NaN", "Infinity", "-Infinity", "1e2", "1E2", "1,000.00", "HK$10.00", ""],
)
def test_fin05_rejects_inexact_or_non_finite_amounts(value: str) -> None:
    with pytest.raises(MoneyFormatError):
        parse_decimal_to_cents(value)
