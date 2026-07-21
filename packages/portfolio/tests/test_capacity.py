"""Rolling-ADV capacity computation — pure, no store access."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from finforge_core.models.facts import Quote
from finforge_portfolio.capacity import compute_rolling_adv

NOW = datetime(2026, 7, 3, tzinfo=UTC)


def _quote(price: str, volume: int | None) -> Quote:
    return Quote(
        ticker="MNKD",
        source="test:quote",
        fetched_at=NOW,
        observed_at=NOW,
        price=Decimal(price),
        volume=volume,
    )


def test_averages_dollar_volume_across_quotes() -> None:
    quotes = [_quote("5.00", 1_000_000), _quote("6.00", 2_000_000)]
    tag = compute_rolling_adv("MNKD", quotes, window_days=30)
    # (5*1M + 6*2M) / 2 = 8.5M
    assert tag.rolling_adv_usd == 8_500_000.0
    assert tag.n_observations == 2
    assert tag.window_days == 30


def test_quotes_without_volume_are_excluded_not_zeroed() -> None:
    quotes = [_quote("5.00", 1_000_000), _quote("6.00", None)]
    tag = compute_rolling_adv("MNKD", quotes, window_days=30)
    assert tag.n_observations == 1  # the no-volume quote doesn't count
    assert tag.rolling_adv_usd == 5_000_000.0


def test_empty_window_is_none_not_zero() -> None:
    # An honest "unknown" - a $0 ADV would misleadingly read as "provably
    # illiquid" rather than "no data in this window".
    tag = compute_rolling_adv("MNKD", [], window_days=30)
    assert tag.rolling_adv_usd is None
    assert tag.n_observations == 0


def test_all_quotes_missing_volume_is_none() -> None:
    quotes = [_quote("5.00", None), _quote("6.00", None)]
    tag = compute_rolling_adv("MNKD", quotes, window_days=30)
    assert tag.rolling_adv_usd is None
    assert tag.n_observations == 0
