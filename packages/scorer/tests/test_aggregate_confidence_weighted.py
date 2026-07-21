"""Tests for the confidence-weighted aggregator."""

from __future__ import annotations

import pytest
from finforge_core.models.scoring import CriterionScore
from finforge_scorer.aggregate import (
    AGGREGATE_VERSION,
    LEGACY_MEAN_VERSION,
    aggregate_scorecard,
)


def _crit(cid: int, score: float, confidence: float) -> CriterionScore:
    return CriterionScore(
        criterion_id=cid,
        criterion_name=f"c_{cid}",
        score=score,
        confidence=confidence,
        evidence_fact_ids=[],
        rubric_version="v1",
        rationale="r",
    )


def test_default_is_confidence_weighted() -> None:
    # A high-score / low-confidence criterion should be pulled toward the
    # high-confidence one. scores 1.0@0.1 and 0.0@0.9 -> (0.1)/(1.0) = 0.1.
    crits = [_crit(1, 1.0, 0.1), _crit(2, 0.0, 0.9)]
    run = aggregate_scorecard(ticker="MNKD", criterion_scores=crits)
    assert run.aggregate_score == pytest.approx(0.1)
    assert run.aggregate_method == AGGREGATE_VERSION


def test_low_confidence_stub_counts_less_than_evidenced_criterion() -> None:
    # The whole point of the migration: a constant stub at confidence 0.2 must
    # not count the same as a fully-evidenced criterion at confidence 1.0.
    weighted = aggregate_scorecard(
        ticker="MNKD",
        criterion_scores=[_crit(1, 1.0, 0.2), _crit(2, 0.0, 1.0)],
    ).aggregate_score
    plain_mean = (1.0 + 0.0) / 2
    assert weighted < plain_mean  # 0.2/1.2 ~= 0.167 < 0.5


def test_equal_confidence_equals_mean() -> None:
    crits = [_crit(1, 1.0, 1.0), _crit(2, 0.0, 1.0), _crit(3, 0.5, 1.0)]
    run = aggregate_scorecard(ticker="MNKD", criterion_scores=crits)
    assert run.aggregate_score == pytest.approx(0.5)


def test_all_zero_confidence_falls_back_to_mean_and_records_it() -> None:
    crits = [_crit(1, 1.0, 0.0), _crit(2, 0.0, 0.0)]
    run = aggregate_scorecard(ticker="MNKD", criterion_scores=crits)
    assert run.aggregate_score == pytest.approx(0.5)
    assert run.aggregate_method == LEGACY_MEAN_VERSION  # honest record of the fallback


def test_legacy_method_is_plain_mean() -> None:
    crits = [_crit(1, 1.0, 0.1), _crit(2, 0.0, 0.9)]
    run = aggregate_scorecard(ticker="MNKD", criterion_scores=crits, method=LEGACY_MEAN_VERSION)
    assert run.aggregate_score == pytest.approx(0.5)
    assert run.aggregate_method == LEGACY_MEAN_VERSION


def test_determinism() -> None:
    crits = [_crit(1, 0.7, 0.6), _crit(2, 0.3, 0.4)]
    a = aggregate_scorecard(ticker="MNKD", criterion_scores=crits).aggregate_score
    b = aggregate_scorecard(ticker="MNKD", criterion_scores=crits).aggregate_score
    assert a == b
