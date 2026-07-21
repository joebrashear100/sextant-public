"""Read queries against scorecard tables."""

from __future__ import annotations

from datetime import datetime

from finforge_core.models.scoring import CriterionScore, ScorecardRun

from finforge_store.db import EvidenceStore


def get_scorecard_run(store: EvidenceStore, scorecard_run_id: str) -> ScorecardRun | None:
    cur = store.conn.execute(
        "SELECT * FROM scorecard_runs WHERE scorecard_run_id = ?",
        (scorecard_run_id,),
    )
    row = cur.fetchone()
    if row is None:
        return None
    crits = store.conn.execute(
        "SELECT * FROM criterion_scores WHERE scorecard_run_id = ? ORDER BY criterion_id",
        (scorecard_run_id,),
    ).fetchall()
    scores: list[CriterionScore] = []
    for c in crits:
        ev = store.conn.execute(
            "SELECT fact_id FROM criterion_evidence "
            "WHERE scorecard_run_id = ? AND criterion_id = ?",
            (scorecard_run_id, c["criterion_id"]),
        ).fetchall()
        scores.append(
            CriterionScore(
                criterion_id=c["criterion_id"],
                criterion_name=c["criterion_name"],
                score=c["score"],
                confidence=c["confidence"],
                evidence_fact_ids=[e["fact_id"] for e in ev],
                rubric_version=c["rubric_version"],
                rationale=c["rationale"],
            )
        )
    return ScorecardRun(
        scorecard_run_id=row["scorecard_run_id"],
        ticker=row["ticker"],
        run_at=datetime.fromisoformat(row["run_at"]),
        criterion_scores=scores,
        aggregate_score=row["aggregate_score"],
        aggregate_method=row["aggregate_method"],
        correlation_id=row["correlation_id"],
    )
