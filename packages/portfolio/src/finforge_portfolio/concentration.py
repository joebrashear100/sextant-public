"""Position concentration metrics."""

from __future__ import annotations

from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict


class ConcentrationReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    by_ticker_pct: dict[str, float]
    largest_ticker: str | None
    largest_pct: float
    top_5_pct: float
    cap_breached: bool
    cap_threshold_pct: float


def compute_concentration(
    weights_by_ticker: dict[str, float],
    *,
    cap_threshold_pct: float = 0.05,
) -> ConcentrationReport:
    """Given {ticker: weight (0..1)}, return a typed concentration report.

    weights are NOT required to sum to 1 (cash and other assets may be excluded).
    """
    if not weights_by_ticker:
        return ConcentrationReport(
            by_ticker_pct={},
            largest_ticker=None,
            largest_pct=0.0,
            top_5_pct=0.0,
            cap_breached=False,
            cap_threshold_pct=cap_threshold_pct,
        )
    sorted_items: Sequence[tuple[str, float]] = sorted(
        weights_by_ticker.items(), key=lambda kv: kv[1], reverse=True
    )
    largest_ticker, largest_pct = sorted_items[0]
    top_5_pct = sum(w for _, w in sorted_items[:5])
    return ConcentrationReport(
        by_ticker_pct=dict(weights_by_ticker),
        largest_ticker=largest_ticker,
        largest_pct=largest_pct,
        top_5_pct=top_5_pct,
        cap_breached=largest_pct > cap_threshold_pct,
        cap_threshold_pct=cap_threshold_pct,
    )
