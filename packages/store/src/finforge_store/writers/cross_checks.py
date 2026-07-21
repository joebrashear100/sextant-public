"""Cross-check writer."""

from __future__ import annotations

from finforge_core.models.scoring import CrossCheck

from finforge_store.db import EvidenceStore


def write_cross_check(store: EvidenceStore, cc: CrossCheck) -> None:
    with store.transaction() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO cross_checks "
            "(cross_check_id, primary_fact_id, secondary_fact_id, metric_name, "
            " primary_value, secondary_value, delta_pct, agrees, threshold_pct, checked_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                cc.cross_check_id,
                cc.primary_fact_id,
                cc.secondary_fact_id,
                cc.metric_name,
                str(cc.primary_value),
                str(cc.secondary_value),
                cc.delta_pct,
                1 if cc.agrees else 0,
                cc.threshold_pct,
                cc.checked_at.isoformat(),
            ),
        )
