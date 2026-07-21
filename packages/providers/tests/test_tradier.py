"""Tradier fixture-replay tests: iv_percentile summary + full options chain."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from finforge_core.enums import FactKind
from finforge_core.models.facts import OptionsChain
from finforge_core.protocols import Provider
from finforge_providers.tradier import TradierProvider


def test_fetch_returns_iv_percentile_first() -> None:
    p = TradierProvider()
    facts = p.fetch("MNKD")
    f = facts[0]
    assert f.kind == FactKind.FUNDAMENTAL_METRIC
    assert f.metric_name == "iv_percentile"


def test_iv_percentile_value() -> None:
    p = TradierProvider()
    facts = p.fetch("MNKD")
    assert facts[0].metric_value == Decimal("0.78")  # type: ignore[union-attr]


def test_period_default_30d() -> None:
    p = TradierProvider()
    facts = p.fetch("MNKD")
    assert facts[0].period == "30d"  # type: ignore[union-attr]


def test_fetch_also_returns_full_options_chain() -> None:
    p = TradierProvider()
    facts = p.fetch("MNKD")
    chain = [f for f in facts if isinstance(f, OptionsChain)]
    assert len(chain) == 4  # matches the fixture's 4 contracts
    assert all(f.kind == FactKind.OPTIONS_CHAIN for f in chain)


def test_options_chain_contract_fields() -> None:
    p = TradierProvider()
    facts = p.fetch("MNKD")
    chain = [f for f in facts if isinstance(f, OptionsChain)]
    call_5_aug = next(c for c in chain if c.option_type == "call" and c.strike == Decimal("5.00"))
    assert call_5_aug.expiration.isoformat() == "2026-08-21"
    assert call_5_aug.bid == Decimal("0.45")
    assert call_5_aug.ask == Decimal("0.50")
    assert call_5_aug.open_interest == 1450
    assert call_5_aug.delta == 0.54


def test_options_chain_observed_at_is_snapshot_time_not_period_end() -> None:
    # Continuous market data, not a periodic report (ADR-0033) - observed_at
    # is simply when the snapshot was captured, no publication-lag modeling.
    p = TradierProvider()
    facts = p.fetch("MNKD")
    chain = [f for f in facts if isinstance(f, OptionsChain)]
    assert all(c.observed_at == datetime(2026, 7, 3, 20, 0, tzinfo=UTC) for c in chain)


def test_provider_protocol_compliance() -> None:
    p: Provider = TradierProvider()
    assert p.name == "tradier"


def test_unknown_ticker_raises() -> None:
    p = TradierProvider()
    with pytest.raises(FileNotFoundError):
        p.fetch("UNKNOWN_TICKER")


def test_live_fetch_raises_not_implemented(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINFORGE_FIXTURE_MODE", "0")
    p = TradierProvider()
    with pytest.raises(NotImplementedError, match="funded/sandbox account"):
        p.fetch("MNKD")
