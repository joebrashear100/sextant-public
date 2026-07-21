"""Factor/risk-premia exposure scoring tests (ADR-0036)."""

from __future__ import annotations

import math

import pytest
from finforge_portfolio.factor_exposure import (
    RawFactorInputs,
    compute_factor_scores,
    tilt_weights,
)


def _inputs(
    ticker: str,
    *,
    price: float | None = 10.0,
    book_value_per_share: float | None = 5.0,
    return_on_equity: float | None = 0.10,
    market_cap_usd: float | None = 1_000_000_000.0,
    trailing_return_pct: float | None = 0.05,
) -> RawFactorInputs:
    return RawFactorInputs(
        ticker=ticker,
        price=price,
        book_value_per_share=book_value_per_share,
        return_on_equity=return_on_equity,
        market_cap_usd=market_cap_usd,
        trailing_return_pct=trailing_return_pct,
    )


def test_cheaper_book_to_market_scores_higher_on_value() -> None:
    # CHEAP: book_value 8 / price 10 = 0.8 book-to-market (cheap).
    # RICH:  book_value 1 / price 10 = 0.1 book-to-market (expensive).
    cheap = _inputs("CHEAP", book_value_per_share=8.0)
    rich = _inputs("RICH", book_value_per_share=1.0)
    report = compute_factor_scores([cheap, rich])
    by_ticker = {s.ticker: s for s in report.scores}
    assert by_ticker["CHEAP"].value_score is not None
    assert by_ticker["RICH"].value_score is not None
    assert by_ticker["CHEAP"].value_score > by_ticker["RICH"].value_score


def test_smaller_market_cap_scores_higher_on_size() -> None:
    small = _inputs("SMALL", market_cap_usd=50_000_000.0)
    large = _inputs("LARGE", market_cap_usd=500_000_000_000.0)
    report = compute_factor_scores([small, large])
    by_ticker = {s.ticker: s for s in report.scores}
    assert by_ticker["SMALL"].size_score is not None
    assert by_ticker["LARGE"].size_score is not None
    assert by_ticker["SMALL"].size_score > by_ticker["LARGE"].size_score


def test_higher_roe_scores_higher_on_quality_even_when_negative() -> None:
    # A loss-making biotech (-34% ROE) vs. a profitable one (+18%) - negative
    # quality is real, honest data, never clamped to zero or hidden.
    profitable = _inputs("PROFIT", return_on_equity=0.18)
    lossmaking = _inputs("LOSS", return_on_equity=-0.34)
    report = compute_factor_scores([profitable, lossmaking])
    by_ticker = {s.ticker: s for s in report.scores}
    assert by_ticker["LOSS"].quality_score is not None
    assert by_ticker["PROFIT"].quality_score is not None
    assert by_ticker["PROFIT"].quality_score > by_ticker["LOSS"].quality_score


def test_stronger_trailing_return_scores_higher_on_momentum() -> None:
    hot = _inputs("HOT", trailing_return_pct=0.40)
    cold = _inputs("COLD", trailing_return_pct=-0.20)
    report = compute_factor_scores([hot, cold])
    by_ticker = {s.ticker: s for s in report.scores}
    assert by_ticker["HOT"].momentum_score is not None
    assert by_ticker["COLD"].momentum_score is not None
    assert by_ticker["HOT"].momentum_score > by_ticker["COLD"].momentum_score


def test_missing_factor_data_is_none_never_a_fabricated_neutral() -> None:
    # No book_value_per_share at all -> value_score is None, not 0.0 (0.0 would
    # misreport "known to be average" when the truth is "no data exists").
    missing_value = _inputs("MISSING", book_value_per_share=None)
    peer = _inputs("PEER")
    report = compute_factor_scores([missing_value, peer])
    missing = next(s for s in report.scores if s.ticker == "MISSING")
    assert missing.value_score is None
    assert missing.momentum_score is not None  # the other three factors still compute
    assert missing.factors_available == 3


def test_composite_withheld_below_min_factors_required() -> None:
    # Only 1 of 4 factors present (momentum) - below the default min of 2 -
    # composite is withheld (None), not averaged over a single, thin signal.
    thin = _inputs(
        "THIN",
        book_value_per_share=None,
        return_on_equity=None,
        market_cap_usd=None,
        trailing_return_pct=0.10,
    )
    peer = _inputs("PEER")
    report = compute_factor_scores([thin, peer])
    thin_score = next(s for s in report.scores if s.ticker == "THIN")
    assert thin_score.factors_available == 1
    assert thin_score.composite_score is None


def test_composite_averages_only_available_factors() -> None:
    # A ticker with exactly 2 of 4 factors gets a composite averaging only
    # those two - not diluted by two absent factors defaulting to 0.
    two_factor = _inputs(
        "TWO",
        book_value_per_share=None,
        market_cap_usd=None,
    )
    peer = _inputs("PEER", return_on_equity=0.20, trailing_return_pct=0.20)
    report = compute_factor_scores([two_factor, peer])
    two = next(s for s in report.scores if s.ticker == "TWO")
    assert two.factors_available == 2
    assert two.composite_score is not None
    assert two.momentum_score is not None
    assert two.quality_score is not None
    assert two.composite_score == pytest.approx((two.momentum_score + two.quality_score) / 2)


def test_single_ticker_universe_scores_zero_no_dispersion() -> None:
    # Nothing to compare against - z-score is 0.0 (neutral), not a crash or a
    # divide-by-zero.
    report = compute_factor_scores([_inputs("ALONE")])
    solo = report.scores[0]
    assert solo.value_score == 0.0
    assert solo.momentum_score == 0.0
    assert solo.quality_score == 0.0
    assert solo.size_score == 0.0


def test_identical_values_across_universe_score_zero_not_divide_by_zero() -> None:
    a = _inputs("A", return_on_equity=0.10)
    b = _inputs("B", return_on_equity=0.10)
    report = compute_factor_scores([a, b])
    assert all(s.quality_score == 0.0 for s in report.scores)


def test_empty_universe_returns_empty_report() -> None:
    report = compute_factor_scores([])
    assert report.scores == []


def test_zscore_values_are_finite_not_nan() -> None:
    small = _inputs("A", market_cap_usd=1.0)
    large = _inputs("B", market_cap_usd=1e15)
    report = compute_factor_scores([small, large])
    for s in report.scores:
        assert s.size_score is not None
        assert math.isfinite(s.size_score)


# -- tilt_weights --------------------------------------------------------------


def test_tilt_weights_equal_weights_all_ranked_tickers_by_default() -> None:
    report = compute_factor_scores([_inputs("A"), _inputs("B", book_value_per_share=9.0)])
    weights = tilt_weights(report)
    assert set(weights) == {"A", "B"}
    assert weights["A"] == pytest.approx(0.5)
    assert weights["B"] == pytest.approx(0.5)


def test_tilt_weights_top_n_keeps_only_the_best_composites() -> None:
    cheap = _inputs("CHEAP", book_value_per_share=9.0)
    mid = _inputs("MID", book_value_per_share=5.0)
    rich = _inputs("RICH", book_value_per_share=1.0)
    report = compute_factor_scores([cheap, mid, rich])
    weights = tilt_weights(report, top_n=1)
    assert weights == {"CHEAP": 1.0}


def test_tilt_weights_excludes_tickers_with_withheld_composite() -> None:
    ranked = _inputs("RANKED")
    unranked = _inputs(
        "UNRANKED",
        book_value_per_share=None,
        return_on_equity=None,
        market_cap_usd=None,
        trailing_return_pct=0.10,  # only 1 factor -> composite withheld
    )
    report = compute_factor_scores([ranked, unranked])
    weights = tilt_weights(report)
    assert "UNRANKED" not in weights
    assert weights == {"RANKED": 1.0}


def test_tilt_weights_empty_report_returns_empty_weights() -> None:
    assert tilt_weights(compute_factor_scores([])) == {}
