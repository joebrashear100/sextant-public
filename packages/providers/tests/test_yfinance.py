"""yfinance fixture-replay tests."""

from __future__ import annotations

from decimal import Decimal

from finforge_core.protocols import Provider
from finforge_providers.yfinance import YFinanceProvider


def test_fetch_returns_quote() -> None:
    p = YFinanceProvider()
    facts = p.fetch("MNKD")
    assert len(facts) == 1
    q = facts[0]
    assert q.ticker == "MNKD"
    assert q.source == "yfinance:quote"
    assert q.price == Decimal("5.26")
    assert q.volume == 1_480_000


def test_provider_protocol_compliance() -> None:
    p: Provider = YFinanceProvider()
    assert p.name == "yfinance"
