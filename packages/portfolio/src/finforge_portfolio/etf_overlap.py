"""ETF overlap analysis: how much of holdings duplicate via ETF positions."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class ETFOverlapReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    total_etf_weight: float
    overlap_by_ticker: dict[str, float]
    duplicate_exposure_pct: float


def compute_etf_overlap(
    direct_weights_by_ticker: dict[str, float],
    etf_holdings_by_etf: dict[str, dict[str, float]],
    etf_weights_by_etf: dict[str, float],
) -> ETFOverlapReport:
    """Compute aggregate exposure to each ticker (direct + via ETFs).

    `etf_holdings_by_etf[E]` = {ticker: pct of ETF NAV in that ticker}.
    `etf_weights_by_etf[E]` = ETF E's weight in our portfolio (0..1).

    Returns the duplicate-exposure pct (sum of min(direct, etf-derived) per ticker).
    """
    overlap: dict[str, float] = {}
    total_etf_weight = sum(etf_weights_by_etf.values())
    for etf_symbol, etf_w in etf_weights_by_etf.items():
        holdings = etf_holdings_by_etf.get(etf_symbol, {})
        for ticker, holding_pct in holdings.items():
            overlap[ticker] = overlap.get(ticker, 0.0) + etf_w * holding_pct
    duplicate = 0.0
    for ticker, etf_exposure in overlap.items():
        direct = direct_weights_by_ticker.get(ticker, 0.0)
        duplicate += min(direct, etf_exposure)
    return ETFOverlapReport(
        total_etf_weight=total_etf_weight,
        overlap_by_ticker=overlap,
        duplicate_exposure_pct=duplicate,
    )
