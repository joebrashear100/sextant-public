"""Aggregator tests."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

import pytest
from finforge_core.models.scoring import CriterionScore
from finforge_core.models.state import TradingStateSnapshot
from finforge_scorer.aggregate import (
    AGGREGATE_VERSION,
    aggregate_full_scorecard,
    aggregate_scorecard,
    default_scorers,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from finforge_core.models.facts import Catalyst, Fact, InsiderTransaction, Quote

    SnapshotFactory = Callable[[Sequence[Fact]], TradingStateSnapshot]


def _criterion(cid: int, score: float) -> CriterionScore:
    return CriterionScore(
        criterion_id=cid,
        criterion_name=f"c_{cid}",
        score=score,
        confidence=1.0,
        evidence_fact_ids=[],
        rubric_version="v1",
        rationale="r",
    )


def test_aggregate_equal_confidence_is_mean() -> None:
    # All fixtures here are confidence 1.0, so the confidence-weighted default
    # collapses to the plain mean — and records the confidence-weighted method.
    crits = [_criterion(1, 1.0), _criterion(2, 0.0), _criterion(3, 0.5)]
    sr = aggregate_scorecard(ticker="MNKD", criterion_scores=crits)
    assert sr.aggregate_score == pytest.approx(0.5)
    assert sr.aggregate_method == AGGREGATE_VERSION
    assert sr.ticker == "MNKD"


def test_aggregate_empty_raises() -> None:
    with pytest.raises(ValueError, match="empty"):
        aggregate_scorecard(ticker="MNKD", criterion_scores=[])


def test_aggregate_carries_correlation_id() -> None:
    sr = aggregate_scorecard(
        ticker="MNKD",
        criterion_scores=[_criterion(1, 0.7)],
        correlation_id="corr-1",
    )
    assert sr.correlation_id == "corr-1"


def test_default_scorers_yields_twelve(today: datetime) -> None:
    scorers = default_scorers(today=today)
    assert len(scorers) == 12
    ids = [s.criterion_id for s in scorers]
    assert ids == list(range(1, 13))


def test_aggregate_full_scorecard_runs_all_twelve(
    today: datetime,
) -> None:
    state = TradingStateSnapshot(
        snapshot_id="snap-empty",
        ticker="MNKD",
        as_of=today,
        facts=[],
        positions=[],
    )
    sr = aggregate_full_scorecard("MNKD", state, today=today)
    assert len(sr.criterion_scores) == 12
    ids = sorted(c.criterion_id for c in sr.criterion_scores)
    assert ids == list(range(1, 13))
    assert 0.0 <= sr.aggregate_score <= 1.0


def test_aggregate_full_scorecard_threads_correlation(
    today: datetime,
) -> None:
    state = TradingStateSnapshot(
        snapshot_id="snap-corr",
        ticker="MNKD",
        as_of=today,
        facts=[],
        correlation_id="corr-xyz",
    )
    sr = aggregate_full_scorecard("MNKD", state, today=today)
    assert sr.correlation_id == "corr-xyz"


def test_aggregate_full_scorecard_with_facts_changes_score(
    today: datetime,
    upcoming_catalyst: Catalyst,
    insider_buy: InsiderTransaction,
    quote_with_volume: Quote,
) -> None:
    bare = TradingStateSnapshot(
        snapshot_id="bare",
        ticker="MNKD",
        as_of=today,
        facts=[],
    )
    enriched = TradingStateSnapshot(
        snapshot_id="enriched",
        ticker="MNKD",
        as_of=today,
        facts=[upcoming_catalyst, insider_buy, quote_with_volume],
    )
    bare_run = aggregate_full_scorecard("MNKD", bare, today=today)
    enriched_run = aggregate_full_scorecard("MNKD", enriched, today=today)
    assert enriched_run.aggregate_score > bare_run.aggregate_score
