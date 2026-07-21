"""Recommendation writer."""

from __future__ import annotations

from finforge_core.models.scoring import Recommendation

from finforge_store.db import EvidenceStore


def write_recommendation(store: EvidenceStore, rec: Recommendation) -> None:
    with store.transaction() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO recommendations "
            "(recommendation_id, ticker, decision, target_size_pct, rationale, "
            " scorecard_run_id, debate_id, invalidation, catalyst_link, confidence, "
            " expires_at, cost_usd, issued_at, correlation_id, schema_version) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                rec.recommendation_id,
                rec.ticker,
                str(rec.decision),
                rec.target_size_pct,
                rec.rationale,
                rec.scorecard_run_id,
                rec.debate_id,
                rec.invalidation,
                rec.catalyst_link,
                rec.confidence,
                rec.expires_at.isoformat() if rec.expires_at else None,
                str(rec.cost_usd) if rec.cost_usd is not None else None,
                rec.issued_at.isoformat(),
                rec.correlation_id,
                rec.schema_version,
            ),
        )
        conn.execute(
            "DELETE FROM recommendation_rule_checks WHERE recommendation_id = ?",
            (rec.recommendation_id,),
        )
        for rc_id in rec.rule_check_ids:
            conn.execute(
                "INSERT OR IGNORE INTO recommendation_rule_checks "
                "(recommendation_id, rule_check_id) VALUES (?, ?)",
                (rec.recommendation_id, rc_id),
            )
