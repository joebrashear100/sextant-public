"""Tests for scoring records."""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from finforge_core.enums import Recommendation as RecommendationDecision
from finforge_core.models.scoring import CriterionScore, Recommendation, ScorecardRun
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError


def _criterion(cid: int, score: float = 0.5) -> CriterionScore:
    return CriterionScore(
        criterion_id=cid,
        criterion_name=f"criterion_{cid}",
        score=score,
        confidence=0.8,
        evidence_fact_ids=[],
        rubric_version="v1",
        rationale="ok",
    )


def test_scorecard_run_basic() -> None:
    run = ScorecardRun(
        scorecard_run_id=str(uuid.uuid4()),
        ticker="MNKD",
        criterion_scores=[_criterion(c) for c in range(1, 13)],
        aggregate_score=0.5,
    )
    assert len(run.criterion_scores) == 12
    assert run.aggregate_method == "unweighted_mean"


def test_scorecard_rejects_duplicate_criteria() -> None:
    with pytest.raises(ValidationError):
        ScorecardRun(
            scorecard_run_id=str(uuid.uuid4()),
            ticker="MNKD",
            criterion_scores=[_criterion(1), _criterion(1)],
            aggregate_score=0.5,
        )


def test_recommendation_basic() -> None:
    rec = Recommendation(
        recommendation_id=str(uuid.uuid4()),
        ticker="MNKD",
        decision=RecommendationDecision.HOLD,
        rationale="catalyst-rich; await PDUFA",
        scorecard_run_id=str(uuid.uuid4()),
        confidence=0.7,
        cost_usd=Decimal("0.012"),
    )
    assert rec.decision is RecommendationDecision.HOLD


def test_recommendation_rejects_out_of_range_size() -> None:
    with pytest.raises(ValidationError):
        Recommendation(
            recommendation_id="r",
            ticker="MNKD",
            decision=RecommendationDecision.BUY,
            target_size_pct=1.5,
            rationale="x",
            scorecard_run_id="s",
            confidence=0.5,
        )


@given(
    score=st.floats(min_value=0.0, max_value=1.0),
    confidence=st.floats(min_value=0.0, max_value=1.0),
)
def test_criterion_score_property(score: float, confidence: float) -> None:
    cs = CriterionScore(
        criterion_id=1,
        criterion_name="x",
        score=score,
        confidence=confidence,
        evidence_fact_ids=[],
        rubric_version="v1",
        rationale="r",
    )
    assert 0.0 <= cs.score <= 1.0
    assert 0.0 <= cs.confidence <= 1.0
