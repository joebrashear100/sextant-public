"""Finnhub fixture-replay tests."""

from __future__ import annotations

from decimal import Decimal

import pytest
from finforge_core.protocols import Provider
from finforge_providers.finnhub import FinnhubProvider


def test_fetch_returns_quote() -> None:
    p = FinnhubProvider()
    facts = p.fetch("MNKD")
    assert len(facts) == 1
    q = facts[0]
    assert q.ticker == "MNKD"
    assert q.source == "finnhub:quote"
    assert q.price == Decimal("5.25")
    assert q.bid == Decimal("5.24")
    assert q.ask == Decimal("5.26")


def test_fetch_unknown_ticker_raises() -> None:
    p = FinnhubProvider()
    with pytest.raises(FileNotFoundError):
        p.fetch("UNKNOWN_TICKER")


def test_provider_protocol_compliance() -> None:
    p: Provider = FinnhubProvider()
    assert p.name == "finnhub"


def test_content_hash_stable_across_calls() -> None:
    p = FinnhubProvider()
    a = p.fetch("MNKD")[0]
    b = p.fetch("MNKD")[0]
    # fetched_at differs, but content_hash excludes it.
    assert a.content_hash == b.content_hash
