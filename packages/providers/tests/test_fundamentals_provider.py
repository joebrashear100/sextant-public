"""Fundamentals provider — fixture emission + the derivation floor contract.

The load-bearing test is ``test_structural_floor_from_emitted_facts``: the whole
point of this provider is that its emitted ``FundamentalMetric`` names let
``derivation.structural_floor_pct`` fire from hard data. If the metric names ever
drift from ``derivation._CASH_METRICS`` / ``_SHARES_METRICS`` this test fails.
"""

from __future__ import annotations

import sys
import types
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from finforge_core.enums import FactKind
from finforge_core.models.facts import Quote
from finforge_core.protocols import Provider
from finforge_orchestration import derivation
from finforge_providers.fundamentals import FundamentalsProvider


def test_fetch_emits_metrics() -> None:
    facts = FundamentalsProvider().fetch("MNKD")
    names = {f.metric_name for f in facts}
    assert {"cash", "shares_outstanding", "book_value_per_share", "return_on_equity"} <= names
    assert all(f.kind == FactKind.FUNDAMENTAL_METRIC for f in facts)
    assert all(f.ticker == "MNKD" for f in facts)


def test_metric_names_match_derivation_contract() -> None:
    # The provider must emit names derivation actually reads, verified not guessed.
    facts = FundamentalsProvider().fetch("MNKD")
    names = {f.metric_name for f in facts}
    assert names & derivation._CASH_METRICS, "no cash metric derivation would read"
    assert names & derivation._SHARES_METRICS, "no shares metric derivation would read"


def test_metric_values_are_decimal() -> None:
    facts = FundamentalsProvider().fetch("MNKD")
    cash = next(f for f in facts if f.metric_name == "cash")
    assert cash.metric_value == Decimal("250000000")
    assert cash.source == "fundamentals:cash"


def test_book_value_and_roe_are_emitted_including_negative_roe() -> None:
    # MNKD's fixture ROE is negative (-0.34) — a real, common shape for a
    # clinical-stage biotech running at a loss. Never filtered or clamped:
    # a negative quality reading is honest data, not an error to hide.
    facts = FundamentalsProvider().fetch("MNKD")
    by_name = {f.metric_name: f.metric_value for f in facts}
    assert by_name["book_value_per_share"] == Decimal("0.62")
    assert by_name["return_on_equity"] == Decimal("-0.34")


def test_structural_floor_from_emitted_facts() -> None:
    # THE KEY CONTRACT: emitted facts + a Quote -> a sane structural floor.
    quote = Quote(
        ticker="MNKD",
        source="test:quote",
        fetched_at=datetime.now(tz=UTC),
        observed_at=datetime.now(tz=UTC),
        price=Decimal("5.00"),
        volume=1_000_000,
    )
    facts = [*FundamentalsProvider().fetch("MNKD"), quote]
    floor = derivation.structural_floor_pct(facts)
    assert floor is not None
    # cash 250M / shares 280M / price 5.0 = 0.1786 — a sane fraction of price.
    assert 0.0 < floor < 1.0
    assert floor == pytest.approx(250_000_000 / 280_000_000 / 5.0, rel=1e-6)


def test_floor_is_none_without_quote() -> None:
    # Fundamentals alone (no Quote) cannot produce a floor — guards the contract.
    facts = list(FundamentalsProvider().fetch("MNKD"))
    assert derivation.structural_floor_pct(facts) is None


def test_provider_protocol_compliance() -> None:
    p: Provider = FundamentalsProvider()
    assert p.name == "fundamentals"


def test_unknown_ticker_raises() -> None:
    with pytest.raises(FileNotFoundError):
        FundamentalsProvider().fetch("NOPE")


def test_naive_observed_at_is_coerced_to_utc() -> None:
    # The NAIVE fixture has a tz-naive observed_at and two null metrics (ADV,
    # ROE) — the provider stamps UTC and skips both null values, while a
    # present book_value_per_share still comes through (mixed availability is
    # the realistic case a factor sleeve must tolerate, not the exception).
    facts = FundamentalsProvider().fetch("NAIVE")
    names = {f.metric_name for f in facts}
    assert names == {"cash", "shares_outstanding", "book_value_per_share"}
    assert all(f.observed_at.tzinfo is not None for f in facts)


def _fake_yfinance(info: dict[str, object]) -> types.ModuleType:
    module = types.ModuleType("yfinance")

    class _Ticker:
        def __init__(self, _ticker: str) -> None:
            self.info = info

    module.Ticker = _Ticker  # type: ignore[attr-defined]
    return module


def test_live_path_maps_yfinance_info(monkeypatch: pytest.MonkeyPatch) -> None:
    # Force the live branch and inject a fake yfinance module.
    monkeypatch.setattr(
        "finforge_providers.fundamentals.client.fixture_mode_active", lambda: False
    )
    info = {
        "totalCash": 5.0e8,
        "sharesOutstanding": 2.0e8,
        "currentPrice": 10.0,
        "averageVolume": 3_000_000,
        "bookValue": 7.5,
        "returnOnEquity": 0.18,
    }
    monkeypatch.setitem(sys.modules, "yfinance", _fake_yfinance(info))
    facts = FundamentalsProvider().fetch("MNKD")
    by_name = {f.metric_name: f.metric_value for f in facts}
    assert by_name["cash"] == Decimal("500000000.0")
    assert by_name["shares_outstanding"] == Decimal("200000000.0")
    # avg_dollar_volume = price 10 x avg volume 3M = 30M.
    assert by_name["avg_dollar_volume"] == Decimal("30000000.0")
    assert by_name["book_value_per_share"] == Decimal("7.5")
    assert by_name["return_on_equity"] == Decimal("0.18")


def test_live_path_tolerates_missing_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    # Sparse info: no cash / no price -> those metrics drop out, no crash.
    monkeypatch.setattr(
        "finforge_providers.fundamentals.client.fixture_mode_active", lambda: False
    )
    monkeypatch.setitem(sys.modules, "yfinance", _fake_yfinance({"sharesOutstanding": 1.0e8}))
    facts = FundamentalsProvider().fetch("SPARSE")
    assert {f.metric_name for f in facts} == {"shares_outstanding"}
