"""Scorecard run + criterion score writer."""

from __future__ import annotations

from finforge_core.models.scoring import ScorecardRun

from finforge_store.db import EvidenceStore


def write_scorecard_run(store: EvidenceStore, run: ScorecardRun) -> None:
    with store.transaction() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO scorecard_runs "
            "(scorecard_run_id, ticker, run_at, aggregate_score, aggregate_method, correlation_id) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                run.scorecard_run_id,
                run.ticker,
                run.run_at.isoformat(),
                run.aggregate_score,
                run.aggregate_method,
                run.correlation_id,
            ),
        )
        conn.execute(
            "DELETE FROM criterion_scores WHERE scorecard_run_id = ?",
            (run.scorecard_run_id,),
        )
        conn.execute(
            "DELETE FROM criterion_evidence WHERE scorecard_run_id = ?",
            (run.scorecard_run_id,),
        )
        for cs in run.criterion_scores:
            conn.execute(
                "INSERT INTO criterion_scores "
                "(scorecard_run_id, criterion_id, criterion_name, score, confidence, "
                " rubric_version, rationale) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    run.scorecard_run_id,
                    cs.criterion_id,
                    cs.criterion_name,
                    cs.score,
                    cs.confidence,
                    cs.rubric_version,
                    cs.rationale,
                ),
            )
            for fid in cs.evidence_fact_ids:
                conn.execute(
                    "INSERT OR IGNORE INTO criterion_evidence "
                    "(scorecard_run_id, criterion_id, fact_id) VALUES (?, ?, ?)",
                    (run.scorecard_run_id, cs.criterion_id, fid),
                )
