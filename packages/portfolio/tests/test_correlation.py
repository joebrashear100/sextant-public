"""Correlation tests."""

from __future__ import annotations

from finforge_portfolio.correlation import compute_correlation_matrix


def test_perfectly_correlated_pair() -> None:
    series = {"A": [1.0, 2.0, 3.0, 4.0], "B": [10.0, 20.0, 30.0, 40.0]}
    cm = compute_correlation_matrix(series)
    # Returns are identical (100% growth each step), so correlation is 1.0
    assert abs(cm.matrix[0][1] - 1.0) < 1e-6


def test_self_correlation_is_one() -> None:
    cm = compute_correlation_matrix({"A": [1.0, 2.0, 3.0]})
    assert abs(cm.matrix[0][0] - 1.0) < 1e-6


def test_anti_correlated() -> None:
    series = {"A": [1.0, 2.0, 1.0, 2.0], "B": [4.0, 2.0, 4.0, 2.0]}
    cm = compute_correlation_matrix(series)
    assert cm.matrix[0][1] < 0


def test_empty_returns_empty_matrix() -> None:
    cm = compute_correlation_matrix({})
    assert cm.tickers == []
    assert cm.matrix == []
    assert cm.sample_size == 0
