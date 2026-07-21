"""Read helpers for the real-money promotion ledger."""

from __future__ import annotations

from typing import Any

from finforge_store.db import EvidenceStore


def get_promotion(store: EvidenceStore, hypothesis_id: str) -> dict[str, Any] | None:
    """The promotion row for a hypothesis, or None if it was never promoted."""
    cur = store.conn.execute(
        "SELECT hypothesis_id, tier, armed_by, armed_at FROM promotions WHERE hypothesis_id = ?",
        (hypothesis_id,),
    )
    row = cur.fetchone()
    return dict(row) if row is not None else None


def is_live_promoted(store: EvidenceStore, hypothesis_id: str) -> bool:
    """True iff this hypothesis has a ``live_money`` promotion (one of four live gates)."""
    row = get_promotion(store, hypothesis_id)
    return row is not None and row["tier"] == "live_money"


def all_promotions(store: EvidenceStore) -> list[dict[str, Any]]:
    """Every promotion row, newest first (for the shelf/audit)."""
    cur = store.conn.execute(
        "SELECT hypothesis_id, tier, armed_by, armed_at FROM promotions ORDER BY armed_at DESC"
    )
    return [dict(r) for r in cur.fetchall()]
