"""Read queries against the recommendations table + provenance walker."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from finforge_core.enums import Recommendation as RecommendationDecision
from finforge_core.models.scoring import Recommendation

from finforge_store.db import EvidenceStore


def get_recommendation(store: EvidenceStore, recommendation_id: str) -> Recommendation | None:
    cur = store.conn.execute(
        "SELECT * FROM recommendations WHERE recommendation_id = ?",
        (recommendation_id,),
    )
    row = cur.fetchone()
    if row is None:
        return None
    rule_check_rows = store.conn.execute(
        "SELECT rule_check_id FROM recommendation_rule_checks WHERE recommendation_id = ?",
        (recommendation_id,),
    ).fetchall()
    return Recommendation(
        recommendation_id=row["recommendation_id"],
        ticker=row["ticker"],
        decision=RecommendationDecision(row["decision"]),
        target_size_pct=row["target_size_pct"],
        rationale=row["rationale"],
        scorecard_run_id=row["scorecard_run_id"],
        debate_id=row["debate_id"],
        rule_check_ids=[r["rule_check_id"] for r in rule_check_rows],
        invalidation=row["invalidation"] or "",
        catalyst_link=row["catalyst_link"],
        confidence=row["confidence"],
        expires_at=datetime.fromisoformat(row["expires_at"]) if row["expires_at"] else None,
        cost_usd=Decimal(row["cost_usd"]) if row["cost_usd"] else None,
        issued_at=datetime.fromisoformat(row["issued_at"]),
        correlation_id=row["correlation_id"],
    )


def trace_provenance(store: EvidenceStore, recommendation_id: str) -> dict[str, Any]:
    """Walk a recommendation back to every Fact and source it depended on.

    Returned shape:
        {
          "recommendation": {...},
          "scorecard_run": {...},
          "criteria": [
              {"criterion_id": 1, "score": 0.6, "evidence": [{"fact_id": "...", "source": "..."}]},
              ...
          ],
          "rule_checks": [{"rule_id": "...", "passed": True, ...}],
        }
    """
    rec = get_recommendation(store, recommendation_id)
    if rec is None:
        return {"error": f"recommendation {recommendation_id} not found"}

    sc_row = store.conn.execute(
        "SELECT * FROM scorecard_runs WHERE scorecard_run_id = ?",
        (rec.scorecard_run_id,),
    ).fetchone()
    crit_rows = store.conn.execute(
        "SELECT * FROM criterion_scores WHERE scorecard_run_id = ? ORDER BY criterion_id",
        (rec.scorecard_run_id,),
    ).fetchall()

    criteria: list[dict[str, Any]] = []
    for c in crit_rows:
        ev_rows = store.conn.execute(
            "SELECT f.fact_id, f.source, f.kind, f.observed_at "
            "FROM criterion_evidence ce "
            "JOIN facts f ON f.fact_id = ce.fact_id "
            "WHERE ce.scorecard_run_id = ? AND ce.criterion_id = ?",
            (rec.scorecard_run_id, c["criterion_id"]),
        ).fetchall()
        criteria.append(
            {
                "criterion_id": c["criterion_id"],
                "criterion_name": c["criterion_name"],
                "score": c["score"],
                "confidence": c["confidence"],
                "rationale": c["rationale"],
                "evidence": [
                    {
                        "fact_id": e["fact_id"],
                        "source": e["source"],
                        "kind": e["kind"],
                        "observed_at": e["observed_at"],
                    }
                    for e in ev_rows
                ],
            }
        )

    rc_rows = store.conn.execute(
        "SELECT rc.* FROM rule_checks rc "
        "JOIN recommendation_rule_checks rrc ON rrc.rule_check_id = rc.rule_check_id "
        "WHERE rrc.recommendation_id = ?",
        (recommendation_id,),
    ).fetchall()

    return {
        "recommendation": {
            "recommendation_id": rec.recommendation_id,
            "ticker": rec.ticker,
            "decision": str(rec.decision),
            "rationale": rec.rationale,
            "confidence": rec.confidence,
            "issued_at": rec.issued_at.isoformat(),
            "cost_usd": str(rec.cost_usd) if rec.cost_usd else None,
        },
        "scorecard_run": {
            "scorecard_run_id": sc_row["scorecard_run_id"] if sc_row else None,
            "aggregate_score": sc_row["aggregate_score"] if sc_row else None,
            "aggregate_method": sc_row["aggregate_method"] if sc_row else None,
            "run_at": sc_row["run_at"] if sc_row else None,
        },
        "criteria": criteria,
        "rule_checks": [
            {
                "rule_check_id": r["rule_check_id"],
                "rule_id": r["rule_id"],
                "rule_name": r["rule_name"],
                "severity": r["severity"],
                "passed": bool(r["passed"]),
                "rationale": r["rationale"],
                "overridden": bool(r["overridden"]),
            }
            for r in rc_rows
        ],
    }
