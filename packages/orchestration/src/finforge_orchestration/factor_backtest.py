"""Factor-sleeve walk-forward backtest: long-horizon Sharpe/t-stat verification (ADR-0036).

The factor/risk-premia sleeve is a continuous portfolio tilt, not a discrete
graded bet — it doesn't fit the hypothesis -> BH-FDR confirmation pipeline the
rest of the system uses for catalyst-style edges. Its verification is instead
a long-horizon Sharpe ratio and t-stat on a diversified tilt basket versus an
equal-weight benchmark, computed by walking calendar time forward in fixed
rebalance steps, re-tagging the point-in-time-fair factor tilt at each step
(no look-ahead — ``tag_universe_factor_exposure`` never sees a fact whose
``observed_at`` is after the rebalance date), and holding those weights until
the next rebalance to measure a realized return.

Both legs (tilt and equal-weight benchmark) are computed from real ``Quote``
price history already flowing through the store — no new data source. The
paired excess-return series (tilt minus benchmark, period by period) is the
most direct test of whether the tilt adds anything over just holding the
survivorship-safe universe equally weighted.

Honesty guard: each of the three ``ReturnStats`` (tilt, benchmark, excess) is
withheld independently when ITS OWN series has fewer than
``min_periods_required`` observations — mirrors ``finforge_backtest.calibration``'s
``min_sample`` pattern, applied per-series rather than as one all-or-nothing
gate. A store with a full Quote history but no fundamentals data yet (an
expected early state, not an error) can still honestly report benchmark stats
while tilt/excess stay withheld — bundling all three behind the weakest link
would hide genuinely computable information for no honesty benefit. The raw
per-period data is always returned so the caller can see exactly what was
collected and why any given stat wasn't enough.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from finforge_core.enums import FactKind
from finforge_core.logging import get_logger
from finforge_core.models.facts import Quote
from finforge_portfolio.factor_exposure import DEFAULT_MIN_FACTORS_REQUIRED, tilt_weights
from finforge_portfolio.return_stats import ReturnStats, annualized_return_stats
from finforge_store.db import EvidenceStore
from finforge_store.queries.temporal import facts_as_of, universe_as_of
from pydantic import BaseModel, ConfigDict, Field

from finforge_orchestration.factor_exposure_tagging import (
    DEFAULT_MOMENTUM_LOOKBACK_DAYS,
    tag_universe_factor_exposure,
)

logger = get_logger("orchestration.factor_backtest")

DEFAULT_REBALANCE_DAYS = 30
# A year of monthly rebalances - a documented starting point for the honesty
# guard, not a statistically-derived minimum sample size.
DEFAULT_MIN_PERIODS_REQUIRED = 12
_CALENDAR_DAYS_PER_YEAR = 365.25
# A conservative, documented placeholder (ADR-0036) - not fetched from a live
# rate source. Sharpe/t-stat numbers move with this assumption; treat it as an
# honest starting point, the same posture as execution_model.py's
# _IMPACT_COEFFICIENT: a number this system is upfront about, not one dressed
# up as more precise than it is.
DEFAULT_RISK_FREE_RATE_ANNUAL = 0.04


class FactorBacktestPeriod(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    period_start: datetime
    period_end: datetime
    tilt_return_pct: float | None
    n_tilt_tickers: int
    benchmark_return_pct: float | None
    n_benchmark_tickers: int


class FactorBacktestReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    periods: list[FactorBacktestPeriod]
    min_periods_required: int
    tilt_stats: ReturnStats | None = None
    benchmark_stats: ReturnStats | None = None
    excess_stats: ReturnStats | None = None
    notes: list[str] = Field(default_factory=list)


def _latest_price_at(store: EvidenceStore, ticker: str, as_of: datetime) -> float | None:
    quotes = [
        f
        for f in facts_as_of(store, ticker, as_of, kind=FactKind.QUOTE.value)
        if isinstance(f, Quote)
    ]
    return float(quotes[-1].price) if quotes else None


def _weighted_period_return(
    store: EvidenceStore,
    weights: dict[str, float],
    *,
    period_start: datetime,
    period_end: datetime,
) -> tuple[float | None, int]:
    """Realized return of a fixed-weight basket held from ``period_start`` to ``period_end``.

    Renormalizes over whichever held tickers have a valid price at BOTH
    endpoints — a ticker missing a price (a data gap, a mid-period delisting)
    is dropped rather than silently contributing a fabricated 0% return.
    ``None`` when nothing in the basket has a valid return.
    """
    contributions: list[tuple[float, float]] = []
    for ticker, weight in weights.items():
        start_price = _latest_price_at(store, ticker, period_start)
        end_price = _latest_price_at(store, ticker, period_end)
        if start_price is None or end_price is None or start_price <= 0:
            continue
        contributions.append((weight, (end_price - start_price) / start_price))
    if not contributions:
        return None, 0
    total_weight = sum(w for w, _ in contributions)
    if total_weight <= 0:
        return None, 0
    period_return = sum(w * r for w, r in contributions) / total_weight
    return period_return, len(contributions)


def run_factor_backtest(
    store: EvidenceStore,
    *,
    start: datetime,
    end: datetime,
    rebalance_days: int = DEFAULT_REBALANCE_DAYS,
    top_n: int | None = None,
    momentum_lookback_days: int = DEFAULT_MOMENTUM_LOOKBACK_DAYS,
    min_factors_required: int = DEFAULT_MIN_FACTORS_REQUIRED,
    min_periods_required: int = DEFAULT_MIN_PERIODS_REQUIRED,
    risk_free_rate_annual: float = DEFAULT_RISK_FREE_RATE_ANNUAL,
) -> FactorBacktestReport:
    """Walk ``start`` to ``end`` in ``rebalance_days`` steps, scoring the factor tilt.

    Every rebalance date's tilt is computed from ``tag_universe_factor_exposure``
    called with ``as_of`` set to that date — point-in-time-fair by construction,
    the same guarantee the live CLI view relies on. The equal-weight benchmark
    is drawn from ``universe_as_of`` at the same date, so it is survivorship-safe
    too — a ticker delisted mid-backtest simply stops being held or benchmarked
    after that point, not silently kept alive.
    """
    if end <= start:
        raise ValueError(f"end ({end}) must be after start ({start})")
    step = timedelta(days=rebalance_days)
    periods: list[FactorBacktestPeriod] = []

    period_start = start
    while period_start + step <= end:
        period_end = period_start + step
        report = tag_universe_factor_exposure(
            store,
            as_of=period_start,
            momentum_lookback_days=momentum_lookback_days,
            min_factors_required=min_factors_required,
        )
        weights = tilt_weights(report, top_n=top_n)
        tilt_return, n_tilt = _weighted_period_return(
            store, weights, period_start=period_start, period_end=period_end
        )

        benchmark_weights = dict.fromkeys(universe_as_of(store, period_start), 1.0)
        benchmark_return, n_bench = _weighted_period_return(
            store, benchmark_weights, period_start=period_start, period_end=period_end
        )

        periods.append(
            FactorBacktestPeriod(
                period_start=period_start,
                period_end=period_end,
                tilt_return_pct=tilt_return,
                n_tilt_tickers=n_tilt,
                benchmark_return_pct=benchmark_return,
                n_benchmark_tickers=n_bench,
            )
        )
        period_start = period_end

    periods_per_year = _CALENDAR_DAYS_PER_YEAR / rebalance_days
    tilt_series = [p.tilt_return_pct for p in periods if p.tilt_return_pct is not None]
    benchmark_series = [
        p.benchmark_return_pct for p in periods if p.benchmark_return_pct is not None
    ]
    excess_series = [
        p.tilt_return_pct - p.benchmark_return_pct
        for p in periods
        if p.tilt_return_pct is not None and p.benchmark_return_pct is not None
    ]

    notes: list[str] = []

    def _stats_or_withhold(series: list[float], label: str, rf_annual: float) -> ReturnStats | None:
        if len(series) < min_periods_required:
            notes.append(
                f"{label}: {len(series)} period(s) < min_periods_required="
                f"{min_periods_required}; withheld until there is enough walk-forward "
                "history to be honest."
            )
            return None
        return annualized_return_stats(
            series, periods_per_year=periods_per_year, risk_free_rate_annual=rf_annual
        )

    tilt_stats = _stats_or_withhold(tilt_series, "tilt", risk_free_rate_annual)
    benchmark_stats = _stats_or_withhold(benchmark_series, "benchmark", risk_free_rate_annual)
    excess_stats = _stats_or_withhold(excess_series, "excess (tilt vs. benchmark)", 0.0)

    logger.info(
        "factor_backtest_scored",
        n_periods=len(periods),
        n_tilt=len(tilt_series),
        n_benchmark=len(benchmark_series),
        n_paired=len(excess_series),
    )
    return FactorBacktestReport(
        periods=periods,
        min_periods_required=min_periods_required,
        tilt_stats=tilt_stats,
        benchmark_stats=benchmark_stats,
        excess_stats=excess_stats,
        notes=notes,
    )
