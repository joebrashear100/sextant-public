"""Factor-sleeve walk-forward backtest: calendar walk, benchmark, honesty guard."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from finforge_core.models.facts import FundamentalMetric, Quote
from finforge_orchestration.factor_backtest import run_factor_backtest
from finforge_store.db import EvidenceStore
from finforge_store.writers.facts import write_fact
from finforge_store.writers.securities import close_security_period, register_security

START = datetime(2020, 1, 1, tzinfo=UTC)
REBALANCE_DAYS = 30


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


def test_end_must_be_after_start(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    with pytest.raises(ValueError, match="must be after"):
        run_factor_backtest(store, start=START, end=START)
    store.close()


def test_period_count_matches_the_calendar_walk(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    end = START + timedelta(days=REBALANCE_DAYS * 3)
    report = run_factor_backtest(
        store, start=START, end=end, rebalance_days=REBALANCE_DAYS, min_periods_required=1
    )
    assert len(report.periods) == 3
    assert report.periods[0].period_start == START
    assert report.periods[0].period_end == START + timedelta(days=REBALANCE_DAYS)
    assert report.periods[-1].period_end == end
    store.close()


def test_benchmark_return_is_the_equal_weight_average_of_the_universe(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    register_security(store, ticker="A", active_from="2019-01-01")
    register_security(store, ticker="B", active_from="2019-01-01")
    end = START + timedelta(days=REBALANCE_DAYS)
    # A gains 10%, B loses 10% over the one period - no fundamentals seeded at
    # all, so no ticker reaches DEFAULT_MIN_FACTORS_REQUIRED and the tilt is
    # empty; this isolates the benchmark leg from any tilt effect.
    write_fact(store, _quote("A", START, "10.00"))
    write_fact(store, _quote("A", end, "11.00"))
    write_fact(store, _quote("B", START, "10.00"))
    write_fact(store, _quote("B", end, "9.00"))

    report = run_factor_backtest(
        store, start=START, end=end, rebalance_days=REBALANCE_DAYS, min_periods_required=1
    )
    assert len(report.periods) == 1
    period = report.periods[0]
    assert period.n_tilt_tickers == 0
    assert period.tilt_return_pct is None
    assert period.n_benchmark_tickers == 2
    assert period.benchmark_return_pct == pytest.approx(0.0)
    store.close()


def test_a_ticker_with_no_price_yet_drops_out_and_renormalizes(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    register_security(store, ticker="A", active_from="2019-01-01")
    # NEW is in the survivorship-safe universe from day one, but its first
    # trade doesn't land until partway through the period - no priceable
    # start price, so it must drop out of that period's return rather than
    # contribute a fabricated 0%, and the survivor alone carries the weight.
    register_security(store, ticker="NEW", active_from="2019-01-01")
    end = START + timedelta(days=REBALANCE_DAYS)
    write_fact(store, _quote("A", START, "10.00"))
    write_fact(store, _quote("A", end, "12.00"))  # +20%
    write_fact(store, _quote("NEW", START + timedelta(days=5), "50.00"))
    write_fact(store, _quote("NEW", end, "55.00"))

    report = run_factor_backtest(
        store, start=START, end=end, rebalance_days=REBALANCE_DAYS, min_periods_required=1
    )
    period = report.periods[0]
    assert period.n_benchmark_tickers == 1
    assert period.benchmark_return_pct == pytest.approx(0.20)
    store.close()


def test_tilt_return_reflects_only_the_tilted_ticker_not_the_full_universe(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    register_security(store, ticker="CHEAP", active_from="2019-01-01")
    register_security(store, ticker="RICH", active_from="2019-01-01")
    end = START + timedelta(days=REBALANCE_DAYS)

    # CHEAP wins on both value (high book-to-market) and quality (high ROE) -
    # top_n=1 should select it alone.
    write_fact(store, _quote("CHEAP", START, "10.00"))
    write_fact(store, _quote("CHEAP", end, "12.00"))  # +20%
    write_fact(store, _metric("CHEAP", START, "book_value_per_share", "8.00"))
    write_fact(store, _metric("CHEAP", START, "return_on_equity", "0.20"))

    write_fact(store, _quote("RICH", START, "10.00"))
    write_fact(store, _quote("RICH", end, "10.50"))  # +5%
    write_fact(store, _metric("RICH", START, "book_value_per_share", "1.00"))
    write_fact(store, _metric("RICH", START, "return_on_equity", "0.05"))

    report = run_factor_backtest(
        store,
        start=START,
        end=end,
        rebalance_days=REBALANCE_DAYS,
        top_n=1,
        min_periods_required=1,
    )
    period = report.periods[0]
    assert period.n_tilt_tickers == 1
    assert period.tilt_return_pct == pytest.approx(0.20)
    # The benchmark, by contrast, blends both tickers.
    assert period.benchmark_return_pct == pytest.approx((0.20 + 0.05) / 2)
    store.close()


def test_delisted_ticker_drops_out_of_the_benchmark_after_its_active_period(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    register_security(store, ticker="LIVE", active_from="2019-01-01")
    register_security(store, ticker="GONE", active_from="2019-01-01")
    period_2_start = START + timedelta(days=REBALANCE_DAYS)
    end = START + timedelta(days=REBALANCE_DAYS * 2)
    close_security_period(
        store,
        ticker="GONE",
        active_from="2019-01-01",
        active_to=period_2_start.date().isoformat(),
        delisted_reason="acquired",
    )
    for ticker in ("LIVE", "GONE"):
        write_fact(store, _quote(ticker, START, "10.00"))
        write_fact(store, _quote(ticker, period_2_start, "11.00"))
    write_fact(store, _quote("LIVE", end, "12.00"))

    report = run_factor_backtest(
        store, start=START, end=end, rebalance_days=REBALANCE_DAYS, min_periods_required=1
    )
    assert len(report.periods) == 2
    assert report.periods[0].n_benchmark_tickers == 2  # GONE still active for period 1
    assert report.periods[1].n_benchmark_tickers == 1  # GONE excluded from period 2's universe
    store.close()


def test_honesty_guard_withholds_stats_below_min_periods_required(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    register_security(store, ticker="A", active_from="2019-01-01")
    end = START + timedelta(days=REBALANCE_DAYS * 2)
    write_fact(store, _quote("A", START, "10.00"))
    write_fact(store, _quote("A", START + timedelta(days=REBALANCE_DAYS), "10.50"))
    write_fact(store, _quote("A", end, "11.00"))

    report = run_factor_backtest(
        store, start=START, end=end, rebalance_days=REBALANCE_DAYS, min_periods_required=100
    )
    assert len(report.periods) == 2  # raw data is still collected...
    assert report.tilt_stats is None  # ...but stats are withheld
    assert report.benchmark_stats is None
    assert report.excess_stats is None
    assert report.notes
    store.close()


def test_benchmark_stats_populate_independently_of_a_tilt_data_gap(tmp_path) -> None:  # type: ignore[no-untyped-def]
    # No fundamentals at all - the tilt can never reach min_factors_required,
    # so tilt/excess stay withheld. But benchmark stats rest entirely on real
    # Quote history, which IS sufficient here - it must not be hidden behind
    # a completely unrelated gap in a different leg.
    store = _store(tmp_path)
    register_security(store, ticker="A", active_from="2019-01-01")
    end = START + timedelta(days=REBALANCE_DAYS * 2)
    write_fact(store, _quote("A", START, "10.00"))
    write_fact(store, _quote("A", START + timedelta(days=REBALANCE_DAYS), "10.50"))
    write_fact(store, _quote("A", end, "11.00"))

    report = run_factor_backtest(
        store, start=START, end=end, rebalance_days=REBALANCE_DAYS, min_periods_required=2
    )
    assert report.benchmark_stats is not None
    assert report.benchmark_stats.n_periods == 2
    assert report.tilt_stats is None
    assert report.excess_stats is None
    assert report.notes  # explains the tilt/excess withholding
    store.close()


def test_all_three_stats_populate_when_both_legs_have_enough_paired_data(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    register_security(store, ticker="CHEAP", active_from="2019-01-01")
    register_security(store, ticker="RICH", active_from="2019-01-01")
    period_2_start = START + timedelta(days=REBALANCE_DAYS)
    end = START + timedelta(days=REBALANCE_DAYS * 2)
    # Seeded once at/near START - still the latest-known value at every later
    # rebalance date, since nothing supersedes it (matches how a real,
    # infrequently-updated fundamental behaves under point-in-time replay).
    write_fact(store, _metric("CHEAP", START, "book_value_per_share", "8.00"))
    write_fact(store, _metric("CHEAP", START, "return_on_equity", "0.20"))
    write_fact(store, _metric("RICH", START, "book_value_per_share", "1.00"))
    write_fact(store, _metric("RICH", START, "return_on_equity", "0.05"))
    for ticker, prices in (
        ("CHEAP", ("10.00", "11.00", "12.00")),
        ("RICH", ("10.00", "10.20", "10.50")),
    ):
        write_fact(store, _quote(ticker, START, prices[0]))
        write_fact(store, _quote(ticker, period_2_start, prices[1]))
        write_fact(store, _quote(ticker, end, prices[2]))

    report = run_factor_backtest(
        store,
        start=START,
        end=end,
        rebalance_days=REBALANCE_DAYS,
        top_n=1,
        min_periods_required=2,
    )
    assert all(p.n_tilt_tickers == 1 for p in report.periods)  # CHEAP alone, every period
    assert report.tilt_stats is not None
    assert report.tilt_stats.n_periods == 2
    assert report.benchmark_stats is not None
    assert report.excess_stats is not None
    assert not report.notes
    store.close()
