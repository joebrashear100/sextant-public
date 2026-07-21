"""Correlation matrix from price-return series.

Pure-Python implementation. No NumPy dependency in POC; sample sizes are small
(handful of tickers). MVP+ may swap in NumPy when it becomes a perf bottleneck.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict


class CorrelationMatrix(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    tickers: list[str]
    matrix: list[list[float]]
    sample_size: int


def _returns(prices: Sequence[float]) -> list[float]:
    if len(prices) < 2:
        return []
    return [
        (prices[i] - prices[i - 1]) / prices[i - 1]
        for i in range(1, len(prices))
        if prices[i - 1] != 0
    ]


def _correlation(a: Sequence[float], b: Sequence[float]) -> float:
    n = min(len(a), len(b))
    if n < 2:
        return 0.0
    mean_a = sum(a[:n]) / n
    mean_b = sum(b[:n]) / n
    num = sum((a[i] - mean_a) * (b[i] - mean_b) for i in range(n))
    var_a = sum((a[i] - mean_a) ** 2 for i in range(n))
    var_b = sum((b[i] - mean_b) ** 2 for i in range(n))
    denom = math.sqrt(var_a * var_b)
    if denom == 0:
        return 0.0
    return num / denom


def compute_correlation_matrix(prices_by_ticker: dict[str, Sequence[float]]) -> CorrelationMatrix:
    """Compute pairwise correlation of returns across tickers."""
    tickers = sorted(prices_by_ticker.keys())
    returns_by_ticker = {t: _returns(prices_by_ticker[t]) for t in tickers}
    sample_size = min(len(r) for r in returns_by_ticker.values()) if returns_by_ticker else 0
    matrix: list[list[float]] = []
    for ti in tickers:
        row: list[float] = []
        for tj in tickers:
            row.append(_correlation(returns_by_ticker[ti], returns_by_ticker[tj]))
        matrix.append(row)
    return CorrelationMatrix(tickers=tickers, matrix=matrix, sample_size=sample_size)
