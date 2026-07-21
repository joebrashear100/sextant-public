"""Writer for the real-money promotion ledger (the quadruple-gated last mile).

Primitive args only. A row here is recorded ONLY by
``finforge_orchestration.promotion.promote_to_live`` after it verified all four
gates - this writer does no checking itself.
"""

from __future__ import annotations

from finforge_store.db import EvidenceStore


def record_promotion(
    store: EvidenceStore,
    *,
    hypothesis_id: str,
    tier: str,
    armed_by: str,
    armed_at: str,
) -> None:
    """Insert or replace a promotion row (idempotent on hypothesis_id)."""
    with store.transaction() as conn:
        conn.execute(
            "INSERT INTO promotions (hypothesis_id, tier, armed_by, armed_at) "
            "VALUES (?, ?, ?, ?) "
            "ON CONFLICT(hypothesis_id) DO UPDATE SET "
            "tier = excluded.tier, armed_by = excluded.armed_by, armed_at = excluded.armed_at",
            (hypothesis_id, tier, armed_by, armed_at),
        )
