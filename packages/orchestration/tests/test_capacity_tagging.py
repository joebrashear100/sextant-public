"""Capacity tagging: point-in-time-fair rolling ADV over the real store."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from finforge_core.models.facts import Quote
from finforge_orchestration.capacity_tagging import tag_universe_capacity
from finforge_store.db import EvidenceStore
from finforge_store.writers.facts import write_fact
from finforge_store.writers.securities import register_security

NOW = datetime(2026, 7, 3, tzinfo=UTC)


def _store(tmp_path) -> EvidenceStore:  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def _quote(ticker: str, observed_at: datetime, price: str, volume: int) -> Quote:
    return Quote(
        ticker=ticker,
        source="test:quote",
        fetched_at=observed_at,
        observed_at=observed_at,
        price=Decimal(price),
        volume=volume,
    )


def test_averages_only_quotes_observed_before_cutoff(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    register_security(store, ticker="MNKD", active_from="2020-01-01")
    write_fact(store, _quote("MNKD", NOW - timedelta(days=2), "5.00", 1_000_000))
    # This one is AFTER the as_of cutoff - must be excluded (point-in-time fairness).
    write_fact(store, _quote("MNKD", NOW + timedelta(days=1), "50.00", 9_000_000))

    tags = tag_universe_capacity(store, as_of=NOW)
    mnkd = next(t for t in tags if t.ticker == "MNKD")
    assert mnkd.n_observations == 1
    assert mnkd.rolling_adv_usd == 5_000_000.0  # NOT influenced by the future quote
    store.close()


def test_windowing_keeps_only_trailing_n(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    register_security(store, ticker="MNKD", active_from="2020-01-01")
    # An old, high-volume quote far outside any reasonable window...
    write_fact(store, _quote("MNKD", NOW - timedelta(days=400), "1.00", 100_000_000))
    # ...plus two recent, real quotes.
    write_fact(store, _quote("MNKD", NOW - timedelta(days=2), "5.00", 1_000_000))
    write_fact(store, _quote("MNKD", NOW - timedelta(days=1), "5.00", 1_000_000))

    tags = tag_universe_capacity(store, as_of=NOW, window_days=2)
    mnkd = next(t for t in tags if t.ticker == "MNKD")
    assert mnkd.n_observations == 2  # the 400-day-old outlier is excluded
    assert mnkd.rolling_adv_usd == 5_000_000.0
    store.close()


def test_delisted_ticker_excluded_from_universe(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    from finforge_store.writers.securities import close_security_period  # noqa: PLC0415

    register_security(store, ticker="DELISTED", active_from="2020-01-01")
    close_security_period(
        store,
        ticker="DELISTED",
        active_from="2020-01-01",
        active_to="2025-01-01",
        delisted_reason="acquired",
    )
    write_fact(store, _quote("DELISTED", NOW - timedelta(days=2), "5.00", 1_000_000))

    tags = tag_universe_capacity(store, as_of=NOW)
    assert not any(t.ticker == "DELISTED" for t in tags)
    store.close()


def test_ticker_with_no_quotes_reports_unknown_not_zero(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    register_security(store, ticker="QUIET", active_from="2020-01-01")

    tags = tag_universe_capacity(store, as_of=NOW)
    quiet = next(t for t in tags if t.ticker == "QUIET")
    assert quiet.rolling_adv_usd is None
    store.close()
