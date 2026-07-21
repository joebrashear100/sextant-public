"""L-001 Cooling-off detector.

Fires when a >5% single-trade loss closed in the last 24h. Returns a
BehavioralFlag for the next-buy intent.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from finforge_store.db import EvidenceStore

from finforge_behavior.flag import BehavioralFlag

_COOLING_WINDOW_HOURS = 24
_LOSS_THRESHOLD_PCT = Decimal("0.05")


def detect_cooling_off(
    store: EvidenceStore,
    *,
    now: datetime | None = None,
) -> BehavioralFlag | None:
    cutoff = (now or datetime.now(tz=UTC)) - timedelta(hours=_COOLING_WINDOW_HOURS)
    rows = store.conn.execute(
        "SELECT * FROM trades WHERE side = 'sell' AND executed_at >= ? "
        "ORDER BY executed_at DESC LIMIT 5",
        (cutoff.isoformat(),),
    ).fetchall()
    for r in rows:
        # POC stub: real impl computes realized loss from matching buy lots.
        # For now, look for an explicit 'loss' marker in notes.
        notes = (r["notes"] or "").lower()
        if "loss" in notes or "down" in notes:
            return BehavioralFlag(
                detector="cooling_off",
                severity="warn",
                pattern_id="L-001",
                title=f"Cooling-off: recent {r['ticker']} loss within {_COOLING_WINDOW_HOURS}h",
                rationale=(
                    f"Recent sell of {r['ticker']} on {r['executed_at']} flagged. "
                    "24h cooling-off window applies."
                ),
                evidence_trade_ids=[r["trade_id"]],
            )
    return None
