"""Factor-sleeve backtest view renderer."""

from __future__ import annotations

from datetime import UTC, datetime

from finforge_orchestration.factor_backtest import FactorBacktestPeriod, FactorBacktestReport
from finforge_portfolio.return_stats import ReturnStats
from finforge_views.factor_backtest import render_factor_backtest

NOW = datetime(2026, 7, 3, tzinfo=UTC)


def _period(n: int) -> FactorBacktestPeriod:
    return FactorBacktestPeriod(
        period_start=NOW,
        period_end=NOW,
        tilt_return_pct=0.02 * n,
        n_tilt_tickers=1,
        benchmark_return_pct=0.01 * n,
        n_benchmark_tickers=2,
    )


def test_render_full_report_shows_all_three_stat_blocks() -> None:
    report = FactorBacktestReport(
        periods=[_period(1), _period(2)],
        min_periods_required=2,
        tilt_stats=ReturnStats(
            n_periods=2,
            mean_period_return_pct=0.03,
            annualized_return_pct=0.36,
            annualized_vol_pct=0.05,
            sharpe_ratio=1.5,
            t_stat=2.1,
        ),
        benchmark_stats=ReturnStats(
            n_periods=2,
            mean_period_return_pct=0.015,
            annualized_return_pct=0.18,
            annualized_vol_pct=0.03,
            sharpe_ratio=1.0,
            t_stat=1.2,
        ),
        excess_stats=ReturnStats(
            n_periods=2,
            mean_period_return_pct=0.015,
            annualized_return_pct=0.18,
            annualized_vol_pct=None,
            sharpe_ratio=None,
            t_stat=None,
        ),
        notes=[],
    )
    text = render_factor_backtest(report)
    assert "# Factor-sleeve backtest" in text
    assert "## Tilt" in text
    assert "Sharpe ratio: **+1.50**" in text
    assert "## Benchmark (equal-weight universe)" in text
    assert "t-stat: **+1.20**" in text
    assert "## Excess (tilt minus benchmark, paired periods)" in text
    assert "not a p-value" in text
    assert "withheld" not in text


def test_render_withheld_report_shows_notes_and_no_stats() -> None:
    report = FactorBacktestReport(
        periods=[_period(1)],
        min_periods_required=12,
        tilt_stats=None,
        benchmark_stats=None,
        excess_stats=None,
        notes=[
            "tilt: 1 period(s) < min_periods_required=12; withheld until there is "
            "enough walk-forward history to be honest."
        ],
    )
    text = render_factor_backtest(report)
    assert "withheld until there is enough walk-forward history" in text
    assert "Sharpe ratio" not in text
    assert "annualized return" not in text
