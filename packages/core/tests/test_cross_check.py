"""Tests for cross-check helper."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from finforge_core.cross_check import cross_check
from finforge_core.models.facts import Quote


def _quote(ticker: str, source: str, price: Decimal) -> Quote:
    ts = datetime(2026, 5, 15, 12, 0, 0, tzinfo=UTC)
    return Quote(ticker=ticker, source=source, fetched_at=ts, observed_at=ts, price=price)


def test_cross_check_agrees_within_threshold() -> None:
    a = _quote("MNKD", "finnhub:quote", Decimal("5.25"))
    b = _quote("MNKD", "yfinance:quote", Decimal("5.26"))
    cc = cross_check(a, b, metric_name="price", primary_value=a.price, secondary_value=b.price)
    assert cc.agrees is True
    assert cc.delta_pct < 0.005


def test_cross_check_disagrees_above_threshold() -> None:
    a = _quote("MNKD", "finnhub:quote", Decimal("5.25"))
    b = _quote("MNKD", "yfinance:quote", Decimal("6.00"))
    cc = cross_check(a, b, metric_name="price", primary_value=a.price, secondary_value=b.price)
    assert cc.agrees is False
    assert cc.delta_pct > 0.10


def test_cross_check_zero_handling() -> None:
    a = _quote("MNKD", "finnhub:quote", Decimal("0.01"))
    b = _quote("MNKD", "yfinance:quote", Decimal("0.01"))
    cc = cross_check(
        a, b, metric_name="price", primary_value=Decimal("0"), secondary_value=Decimal("0")
    )
    assert cc.delta_pct == 0.0
    assert cc.agrees is True
