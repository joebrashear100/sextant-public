"""Annualized return statistics: return, volatility, Sharpe ratio, t-stat."""

from __future__ import annotations

import math

import pytest
from finforge_portfolio.return_stats import annualized_return_stats


def test_none_below_two_periods() -> None:
    assert annualized_return_stats([], periods_per_year=12) is None
    assert annualized_return_stats([0.05], periods_per_year=12) is None


def test_annualized_return_scales_mean_by_periods_per_year() -> None:
    stats = annualized_return_stats([0.01, 0.01, 0.01, 0.01], periods_per_year=12)
    assert stats is not None
    assert stats.n_periods == 4
    assert stats.mean_period_return_pct == pytest.approx(0.01)
    assert stats.annualized_return_pct == pytest.approx(0.12)


def test_zero_variance_series_withholds_vol_sharpe_t_stat_not_divide_by_zero() -> None:
    # Every period returns identically - there is no real dispersion to
    # annualize a volatility or Sharpe ratio from, so those stay None while
    # the (perfectly well-defined) mean/annualized return still report.
    stats = annualized_return_stats([0.02, 0.02, 0.02], periods_per_year=12)
    assert stats is not None
    assert stats.annualized_return_pct == pytest.approx(0.24)
    assert stats.annualized_vol_pct is None
    assert stats.sharpe_ratio is None
    assert stats.t_stat is None


def test_positive_dispersion_produces_finite_vol_sharpe_t_stat() -> None:
    returns = [0.02, -0.01, 0.03, 0.00, 0.01, -0.02]
    stats = annualized_return_stats(returns, periods_per_year=12, risk_free_rate_annual=0.04)
    assert stats is not None
    assert stats.annualized_vol_pct is not None
    assert stats.annualized_vol_pct > 0
    assert stats.sharpe_ratio is not None
    assert math.isfinite(stats.sharpe_ratio)
    assert stats.t_stat is not None
    assert math.isfinite(stats.t_stat)


def test_higher_risk_free_rate_lowers_sharpe_for_the_same_returns() -> None:
    returns = [0.02, -0.01, 0.03, 0.00, 0.01, -0.02]
    low_rf = annualized_return_stats(returns, periods_per_year=12, risk_free_rate_annual=0.0)
    high_rf = annualized_return_stats(returns, periods_per_year=12, risk_free_rate_annual=0.10)
    assert low_rf is not None
    assert high_rf is not None
    assert low_rf.sharpe_ratio is not None
    assert high_rf.sharpe_ratio is not None
    assert high_rf.sharpe_ratio < low_rf.sharpe_ratio
    # The risk-free rate only discounts Sharpe/t-stat, never the reported
    # annualized return itself (that is the strategy's own, undiscounted
    # performance figure).
    assert low_rf.annualized_return_pct == pytest.approx(high_rf.annualized_return_pct)


def test_default_risk_free_rate_is_zero() -> None:
    returns = [0.02, -0.01, 0.03, 0.00]
    default = annualized_return_stats(returns, periods_per_year=12)
    explicit_zero = annualized_return_stats(returns, periods_per_year=12, risk_free_rate_annual=0.0)
    assert default == explicit_zero


def test_more_negative_returns_produce_a_negative_t_stat() -> None:
    losing = [-0.02, -0.03, -0.01, -0.025]
    stats = annualized_return_stats(losing, periods_per_year=12)
    assert stats is not None
    assert stats.t_stat is not None
    assert stats.t_stat < 0
