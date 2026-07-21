"""OpenBB fixture-replay tests."""

from __future__ import annotations

from decimal import Decimal

import pytest
from finforge_core.enums import FactKind
from finforge_core.protocols import Provider
from finforge_providers.openbb import OpenBBProvider


def test_fetch_returns_quote_and_pe() -> None:
    p = OpenBBProvider()
    facts = p.fetch("MNKD")
    assert len(facts) == 2
    kinds = {f.kind for f in facts}
    assert kinds == {FactKind.QUOTE, FactKind.FUNDAMENTAL_METRIC}


def test_pe_metric_value() -> None:
    p = OpenBBProvider()
    facts = p.fetch("MNKD")
    pe = next(f for f in facts if f.kind == FactKind.FUNDAMENTAL_METRIC)
    assert pe.metric_name == "pe_ratio"  # type: ignore[union-attr]
    assert pe.metric_value == Decimal("22.4")  # type: ignore[union-attr]
    assert pe.source == "openbb:fundamentals"


def test_quote_price_decimal() -> None:
    p = OpenBBProvider()
    facts = p.fetch("MNKD")
    quote = next(f for f in facts if f.kind == FactKind.QUOTE)
    assert quote.price == Decimal("5.27")  # type: ignore[union-attr]
    assert quote.source == "openbb:quote"


def test_provider_protocol_compliance() -> None:
    p: Provider = OpenBBProvider()
    assert p.name == "openbb"


def test_unknown_ticker_raises() -> None:
    p = OpenBBProvider()
    with pytest.raises(FileNotFoundError):
        p.fetch("UNKNOWN_TICKER")
