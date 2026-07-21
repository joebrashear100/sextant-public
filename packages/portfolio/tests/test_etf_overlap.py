"""ETF overlap tests."""

from __future__ import annotations

from finforge_portfolio.etf_overlap import compute_etf_overlap


def test_no_overlap_when_no_etfs() -> None:
    r = compute_etf_overlap({"AAPL": 0.05}, {}, {})
    assert r.duplicate_exposure_pct == 0.0
    assert r.overlap_by_ticker == {}


def test_voo_aapl_overlap() -> None:
    direct = {"AAPL": 0.05}
    etf_holdings = {"VOO": {"AAPL": 0.07}}  # AAPL is ~7% of VOO
    etf_weights = {"VOO": 0.50}  # VOO is 50% of our portfolio
    r = compute_etf_overlap(direct, etf_holdings, etf_weights)
    # ETF-derived AAPL exposure: 0.50 * 0.07 = 0.035
    # Direct: 0.05
    # Duplicate = min(direct, etf-derived) = 0.035
    assert abs(r.overlap_by_ticker["AAPL"] - 0.035) < 1e-9
    assert abs(r.duplicate_exposure_pct - 0.035) < 1e-9


def test_total_etf_weight_sums() -> None:
    r = compute_etf_overlap({}, {}, {"VOO": 0.4, "VTI": 0.2})
    assert abs(r.total_etf_weight - 0.6) < 1e-9
