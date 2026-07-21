"""L-002 Loss-aversion detector.

Pattern: holding-period asymmetry — winners closed faster than losers.
Detection: compare median holding-period for winning vs losing closed trades.
"""

from __future__ import annotations

import statistics
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from finforge_store.db import EvidenceStore

from finforge_behavior.flag import BehavioralFlag

_LOOKBACK_DAYS = 365
_MIN_SAMPLE_SIZE = 6
_THRESHOLD_RATIO = 1.5


def detect_loss_aversion(
    store: EvidenceStore,
    *,
    now: datetime | None = None,
) -> BehavioralFlag | None:
    """Compare median holding-period of losing vs winning closed trades.

    Closed-trade approximation (POC): pair each sell with the most-recent
    same-ticker buy. Real impl walks lots; this is the scaffold.
    """
    end = now or datetime.now(tz=UTC)
    start = end - timedelta(days=_LOOKBACK_DAYS)
    trades = store.conn.execute(
        "SELECT * FROM trades WHERE executed_at >= ? ORDER BY executed_at",
        (start.isoformat(),),
    ).fetchall()
    open_buy_by_ticker: dict[str, datetime] = {}
    winners_holding_days: list[int] = []
    losers_holding_days: list[int] = []
    for t in trades:
        side = t["side"]
        ticker = t["ticker"]
        executed = datetime.fromisoformat(t["executed_at"])
        price = Decimal(t["price"])
        if side == "buy":
            open_buy_by_ticker[ticker] = executed
        elif side == "sell":
            buy_at = open_buy_by_ticker.pop(ticker, None)
            if buy_at is None:
                continue
            held = (executed - buy_at).days
            # Crude P/L proxy from notes; real impl uses lot pricing.
            notes = (t["notes"] or "").lower()
            if "loss" in notes or float(price) < 0:
                losers_holding_days.append(held)
            else:
                winners_holding_days.append(held)
    if len(winners_holding_days) < _MIN_SAMPLE_SIZE or len(losers_holding_days) < _MIN_SAMPLE_SIZE:
        return None
    median_w = statistics.median(winners_holding_days)
    median_l = statistics.median(losers_holding_days)
    if median_w == 0:
        return None
    ratio = median_l / median_w
    if ratio < _THRESHOLD_RATIO:
        return None
    return BehavioralFlag(
        detector="loss_aversion",
        severity="advisory",
        pattern_id="L-002",
        title=(f"Loss aversion: losers held {median_l}d (median) vs winners {median_w}d"),
        rationale=(
            f"Trailing {_LOOKBACK_DAYS}d closed trades: winners median hold = {median_w}d, "
            f"losers median hold = {median_l}d. Ratio = {ratio:.2f}x "
            f"(threshold = {_THRESHOLD_RATIO}x)."
        ),
    )
