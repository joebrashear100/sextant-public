"""Factor-exposure tagging: point-in-time-fair factor inputs over the real store."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from finforge_core.models.facts import FundamentalMetric, Quote
from finforge_orchestration.factor_exposure_tagging import (
    factor_inputs_for_ticker,
    tag_universe_factor_exposure,
)
from finforge_store.db import EvidenceStore
from finforge_store.writers.facts import write_fact
from finforge_store.writers.securities import close_security_period, register_security

NOW = datetime(2026, 7, 3, tzinfo=UTC)


def _store(tmp_path) -> EvidenceStore:  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def _quote(ticker: str, observed_at: datetime, price: str) -> Quote:
    return Quote(
        ticker=ticker,
        source="test:quote",
        fetched_at=observed_at,
        observed_at=observed_at,
        price=Decimal(price),
    )


def _metric(ticker: str, observed_at: datetime, name: str, value: str) -> FundamentalMetric:
    return FundamentalMetric(
        ticker=ticker,
        source="test:fundamentals",
        fetched_at=observed_at,
        observed_at=observed_at,
        metric_name=name,
        metric_value=Decimal(value),
        period="TTM",
    )


def test_factor_inputs_combine_latest_quote_and_metrics(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    register_security(store, ticker="MNKD", active_from="2020-01-01")
    write_fact(store, _quote("MNKD", NOW - timedelta(days=1), "10.00"))
    write_fact(store, _metric("MNKD", NOW - timedelta(days=1), "book_value_per_share", "6.00"))
    write_fact(store, _metric("MNKD", NOW - timedelta(days=1), "return_on_equity", "-0.34"))
    write_fact(store, _metric("MNKD", NOW - timedelta(days=1), "shares_outstanding", "1000000"))

    inputs = factor_inputs_for_ticker(store, "MNKD", as_of=NOW)
    assert inputs.price == 10.00
    assert inputs.book_value_per_share == 6.00
    assert inputs.return_on_equity == -0.34
    assert inputs.market_cap_usd == 10_000_000.0  # price 10 x shares 1,000,000
    store.close()


def test_future_facts_excluded_from_point_in_time_read(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    register_security(store, ticker="MNKD", active_from="2020-01-01")
    write_fact(store, _quote("MNKD", NOW - timedelta(days=1), "10.00"))
    # A restated / later fundamental arriving AFTER as_of - must not leak backward.
    write_fact(store, _metric("MNKD", NOW + timedelta(days=1), "return_on_equity", "0.99"))

    inputs = factor_inputs_for_ticker(store, "MNKD", as_of=NOW)
    assert inputs.return_on_equity is None
    store.close()


def test_trailing_return_uses_oldest_and_newest_quote_in_window(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    register_security(store, ticker="MNKD", active_from="2020-01-01")
    write_fact(store, _quote("MNKD", NOW - timedelta(days=10), "10.00"))
    write_fact(store, _quote("MNKD", NOW - timedelta(days=5), "11.00"))
    write_fact(store, _quote("MNKD", NOW - timedelta(days=1), "12.00"))

    inputs = factor_inputs_for_ticker(store, "MNKD", as_of=NOW, momentum_lookback_days=30)
    assert inputs.trailing_return_pct == (12.00 - 10.00) / 10.00
    store.close()


def test_trailing_return_none_when_start_price_is_non_positive(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    register_security(store, ticker="MNKD", active_from="2020-01-01")
    write_fact(store, _quote("MNKD", NOW - timedelta(days=10), "0.00"))
    write_fact(store, _quote("MNKD", NOW - timedelta(days=1), "5.00"))

    inputs = factor_inputs_for_ticker(store, "MNKD", as_of=NOW, momentum_lookback_days=30)
    assert inputs.trailing_return_pct is None
    store.close()


def test_trailing_return_none_with_a_single_quote(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    register_security(store, ticker="MNKD", active_from="2020-01-01")
    write_fact(store, _quote("MNKD", NOW - timedelta(days=1), "10.00"))

    inputs = factor_inputs_for_ticker(store, "MNKD", as_of=NOW)
    assert inputs.trailing_return_pct is None
    store.close()


def test_no_fundamentals_leaves_value_quality_size_none_but_price_present(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    register_security(store, ticker="QUIET", active_from="2020-01-01")
    write_fact(store, _quote("QUIET", NOW - timedelta(days=1), "3.00"))

    inputs = factor_inputs_for_ticker(store, "QUIET", as_of=NOW)
    assert inputs.price == 3.00
    assert inputs.book_value_per_share is None
    assert inputs.return_on_equity is None
    assert inputs.market_cap_usd is None
    store.close()


def test_no_quotes_at_all_leaves_price_and_market_cap_none(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    register_security(store, ticker="NOQUOTE", active_from="2020-01-01")
    write_fact(store, _metric("NOQUOTE", NOW - timedelta(days=1), "shares_outstanding", "500000"))

    inputs = factor_inputs_for_ticker(store, "NOQUOTE", as_of=NOW)
    assert inputs.price is None
    assert inputs.market_cap_usd is None  # shares alone can't make a market cap
    store.close()


def test_tag_universe_excludes_delisted_tickers(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    register_security(store, ticker="LIVE", active_from="2020-01-01")
    register_security(store, ticker="DELISTED", active_from="2020-01-01")
    close_security_period(
        store,
        ticker="DELISTED",
        active_from="2020-01-01",
        active_to="2025-01-01",
        delisted_reason="acquired",
    )
    write_fact(store, _quote("LIVE", NOW - timedelta(days=1), "10.00"))
    write_fact(store, _quote("DELISTED", NOW - timedelta(days=1), "5.00"))

    report = tag_universe_factor_exposure(store, as_of=NOW)
    tickers = {s.ticker for s in report.scores}
    assert "LIVE" in tickers
    assert "DELISTED" not in tickers
    store.close()


def test_tag_universe_produces_a_composite_when_enough_factors_present(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    register_security(store, ticker="A", active_from="2020-01-01")
    register_security(store, ticker="B", active_from="2020-01-01")
    for ticker, price, book_value in (("A", "10.00", "8.00"), ("B", "10.00", "1.00")):
        write_fact(store, _quote(ticker, NOW - timedelta(days=10), price))
        write_fact(store, _quote(ticker, NOW - timedelta(days=1), price))
        write_fact(
            store, _metric(ticker, NOW - timedelta(days=1), "book_value_per_share", book_value)
        )
        write_fact(store, _metric(ticker, NOW - timedelta(days=1), "return_on_equity", "0.10"))

    report = tag_universe_factor_exposure(store, as_of=NOW)
    by_ticker = {s.ticker: s for s in report.scores}
    # value + quality present for both (2 factors) -> composite computed, not withheld.
    assert by_ticker["A"].composite_score is not None
    assert by_ticker["B"].composite_score is not None
    assert by_ticker["A"].value_score is not None
    assert by_ticker["A"].value_score > by_ticker["B"].value_score  # A is cheaper
    store.close()
