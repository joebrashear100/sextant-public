"""SnapTrade fixture-replay tests."""

from __future__ import annotations

from decimal import Decimal

import pytest
from finforge_core.enums import FactKind
from finforge_core.protocols import Provider
from finforge_providers.snaptrade import SnapTradeProvider


def test_fetch_holdings_returns_two_positions() -> None:
    p = SnapTradeProvider()
    holdings = p.fetch_holdings("demo-account")
    assert len(holdings) == 2
    tickers = {h.ticker for h in holdings}
    assert tickers == {"MNKD", "AAPL"}


def test_fetch_filters_by_ticker() -> None:
    p = SnapTradeProvider()
    facts = p.fetch("MNKD")
    assert len(facts) == 1
    assert facts[0].ticker == "MNKD"
    assert facts[0].source == "snaptrade:holdings"
    assert facts[0].price == Decimal("5.27")


def test_fetch_unmatched_ticker_returns_empty() -> None:
    p = SnapTradeProvider()
    facts = p.fetch("NVDA")
    assert facts == []


def test_holdings_emit_quote_facts() -> None:
    p = SnapTradeProvider()
    holdings = p.fetch_holdings("demo-account")
    assert all(h.kind == FactKind.QUOTE for h in holdings)


def test_provider_protocol_compliance() -> None:
    p: Provider = SnapTradeProvider()
    assert p.name == "snaptrade"


def test_unknown_account_raises() -> None:
    p = SnapTradeProvider(account_id="ghost")
    with pytest.raises(FileNotFoundError):
        p.fetch_holdings("ghost")
