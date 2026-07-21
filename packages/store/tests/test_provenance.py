"""Provenance walker — the heart of the POC."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from finforge_core.enums import Recommendation as RecommendationDecision
from finforge_core.models.facts import Quote
from finforge_core.models.scoring import CriterionScore, Recommendation, ScorecardRun
from finforge_store.db import EvidenceStore
from finforge_store.queries.recommendations import trace_provenance
from finforge_store.writers.facts import write_fact
from finforge_store.writers.recommendations import write_recommendation
from finforge_store.writers.scoring import write_scorecard_run


def test_trace_walks_full_chain(store: EvidenceStore) -> None:
    ts = datetime(2026, 5, 15, 12, 0, 0, tzinfo=UTC)
    quote = Quote(
        ticker="MNKD",
        source="finnhub:quote",
        fetched_at=ts,
        observed_at=ts,
        price=Decimal("5.25"),
    )
    write_fact(store, quote)

    sr_id = str(uuid.uuid4())
    write_scorecard_run(
        store,
        ScorecardRun(
            scorecard_run_id=sr_id,
            ticker="MNKD",
            criterion_scores=[
                CriterionScore(
                    criterion_id=8,
                    criterion_name="catalyst_rich",
                    score=1.0,
                    confidence=1.0,
                    evidence_fact_ids=[quote.content_hash],
                    rubric_version="v1",
                    rationale="quote present",
                )
            ],
            aggregate_score=1.0,
        ),
    )

    rec_id = str(uuid.uuid4())
    write_recommendation(
        store,
        Recommendation(
            recommendation_id=rec_id,
            ticker="MNKD",
            decision=RecommendationDecision.HOLD,
            rationale="r",
            scorecard_run_id=sr_id,
            confidence=0.8,
            issued_at=ts,
        ),
    )

    chain = trace_provenance(store, rec_id)
    assert chain["recommendation"]["recommendation_id"] == rec_id
    assert chain["scorecard_run"]["scorecard_run_id"] == sr_id
    assert len(chain["criteria"]) == 1
    crit = chain["criteria"][0]
    assert crit["criterion_id"] == 8
    assert len(crit["evidence"]) == 1
    assert crit["evidence"][0]["fact_id"] == quote.content_hash
    assert crit["evidence"][0]["source"] == "finnhub:quote"


def test_trace_missing_recommendation(store: EvidenceStore) -> None:
    chain = trace_provenance(store, "does-not-exist")
    assert "error" in chain
