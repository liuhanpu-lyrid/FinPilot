"""Estimated DeepSeek prices recorded from the official pricing page on 2026-12-02.

https://api-docs.deepseek.com/quick_start/pricing/

Figures are USD per 1,000,000 tokens at peak hours. They are not invoices.
Peak hours on that page are Monday–Friday 01:00–04:00 and 06:00–10:00 UTC,
excluding Chinese public holidays. The upper bound assumes a cache miss at the
peak input rate. A tighter figure is stored only when the response reports
cache-hit tokens. billed cost is never inferred.
"""

from dataclasses import dataclass
from decimal import Decimal

PRICE_CHECKED_ON = "2026-12-02"
MILLION = Decimal(1_000_000)

# input cache miss, input cache hit, output. Peak USD per 1M tokens.
PEAK_RATES: dict[str, tuple[Decimal, Decimal, Decimal]] = {
    "deepseek-flash": (Decimal("0.30"), Decimal("0.006"), Decimal("1.20")),
    "deepseek-v4-pro": (Decimal("1.32"), Decimal("0.044"), Decimal("3.96")),
}


@dataclass(frozen=True)
class CostEstimate:
    estimated_cost_usd: str | None
    estimated_cost_usd_upper: str | None
    estimated_cost_basis: str | None


def _text(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return format(value.quantize(Decimal("0.00000001")), "f")


def estimate_cost(
    model: str,
    *,
    prompt_tokens: int,
    completion_tokens: int,
    cached_tokens: int | None,
) -> CostEstimate:
    rates = PEAK_RATES.get(model.strip())
    if rates is None or prompt_tokens < 0 or completion_tokens < 0:
        return CostEstimate(None, None, "unknown_model" if model.strip() else None)
    miss_rate, hit_rate, output_rate = rates
    prompt = Decimal(prompt_tokens)
    completion = Decimal(completion_tokens)
    upper = (prompt / MILLION) * miss_rate + (completion / MILLION) * output_rate
    if cached_tokens is None:
        return CostEstimate(_text(upper), _text(upper), "peak_cache_miss_upper_bound")
    if cached_tokens < 0 or cached_tokens > prompt_tokens:
        return CostEstimate(_text(upper), _text(upper), "peak_cache_miss_upper_bound")
    miss = Decimal(prompt_tokens - cached_tokens)
    hit = Decimal(cached_tokens)
    tighter = (miss / MILLION) * miss_rate + (hit / MILLION) * hit_rate + (completion / MILLION) * output_rate
    return CostEstimate(_text(tighter), _text(upper), "peak_with_cache_split")
