"""IRS Section 1091 wash-sale check.

A loss-realizing sell of a security is a wash sale if a "substantially
identical" security is purchased within 30 days before or after the sale.

POC scope: simple per-ticker check. Phase 3 expansion (FF-0090) considers
substantially-identical (e.g. SPY vs VOO).
"""

from __future__ import annotations

from datetime import date, timedelta

from finforge_store.db import EvidenceStore
from pydantic import BaseModel, ConfigDict

WASH_SALE_WINDOW_DAYS = 30


class WashSaleResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    is_wash_sale: bool
    ticker: str
    sell_date: date
    blocking_buy_dates: list[date]
    rationale: str


def check_wash_sale(
    store: EvidenceStore,
    *,
    ticker: str,
    sell_date: date,
) -> WashSaleResult:
    window_start = sell_date - timedelta(days=WASH_SALE_WINDOW_DAYS)
    window_end = sell_date + timedelta(days=WASH_SALE_WINDOW_DAYS)
    rows = store.conn.execute(
        "SELECT executed_at FROM trades WHERE ticker = ? AND side = 'buy' "
        "AND date(executed_at) BETWEEN ? AND ? AND date(executed_at) != ?",
        (ticker, window_start.isoformat(), window_end.isoformat(), sell_date.isoformat()),
    ).fetchall()
    blocking = [date.fromisoformat(r["executed_at"][:10]) for r in rows]
    if blocking:
        return WashSaleResult(
            is_wash_sale=True,
            ticker=ticker,
            sell_date=sell_date,
            blocking_buy_dates=blocking,
            rationale=(
                f"{len(blocking)} buy(s) within ±{WASH_SALE_WINDOW_DAYS}-day window "
                f"of {sell_date} block wash-sale loss recognition."
            ),
        )
    return WashSaleResult(
        is_wash_sale=False,
        ticker=ticker,
        sell_date=sell_date,
        blocking_buy_dates=[],
        rationale=f"No buys within ±{WASH_SALE_WINDOW_DAYS} days of {sell_date}.",
    )
