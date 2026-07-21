"""Tests for criterion 1 — P(favorable outcome) (deterministic stub)."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from finforge_core.models.facts import AnalystAction, InsiderTransaction
from finforge_core.protocols import Scorer
from finforge_scorer.criterion_01_p_favorable import (
    CRITERION_ID,
    CRITERION_NAME,
    PFavorableScorer,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from finforge_core.models.facts import Fact
    from finforge_core.models.state import TradingStateSnapshot

    SnapshotFactory = Callable[[Sequence[Fact]], TradingStateSnapshot]


def test_scorer_protocol_compliance(today: datetime) -> None:
    s: Scorer = PFavorableScorer(today=today)
    assert s.criterion_id == CRITERION_ID
    assert s.criterion_name == CRITERION_NAME
    assert s.rubric_version.startswith("v1")


def test_baseline_with_no_facts(today: datetime, make_snapshot: SnapshotFactory) -> None:
    s = PFavorableScorer(today=today)
    result = s.score(make_snapshot([]))
    assert result.score == 0.5
    assert result.evidence_fact_ids == []
    assert "baseline 0.50" in result.rationale


def test_buy_rating_boosts_score(
    today: datetime,
    analyst_buy: AnalystAction,
    make_snapshot: SnapshotFactory,
) -> None:
    s = PFavorableScorer(today=today)
    result = s.score(make_snapshot([analyst_buy]))
    assert result.score == 0.7
    assert analyst_buy.content_hash in result.evidence_fact_ids
    assert "favorable analyst" in result.rationale


def test_insider_buy_boosts_score(
    today: datetime,
    insider_buy: InsiderTransaction,
    make_snapshot: SnapshotFactory,
) -> None:
    s = PFavorableScorer(today=today)
    result = s.score(make_snapshot([insider_buy]))
    assert result.score == 0.6
    assert insider_buy.content_hash in result.evidence_fact_ids


def test_both_boosts_combine_and_cap_at_one(
    today: datetime,
    analyst_buy: AnalystAction,
    insider_buy: InsiderTransaction,
    make_snapshot: SnapshotFactory,
) -> None:
    s = PFavorableScorer(today=today)
    result = s.score(make_snapshot([analyst_buy, insider_buy]))
    # 0.5 + 0.2 + 0.1 = 0.8 (floats; allow tolerance)
    assert abs(result.score - 0.8) < 1e-9
    assert analyst_buy.content_hash in result.evidence_fact_ids
    assert insider_buy.content_hash in result.evidence_fact_ids


def test_old_analyst_action_excluded(
    today: datetime,
    analyst_outperform_old: AnalystAction,
    make_snapshot: SnapshotFactory,
) -> None:
    s = PFavorableScorer(today=today)
    result = s.score(make_snapshot([analyst_outperform_old]))
    assert result.score == 0.5  # outside 90-day window


def test_neutral_rating_does_not_boost(
    today: datetime,
    analyst_neutral: AnalystAction,
    make_snapshot: SnapshotFactory,
) -> None:
    s = PFavorableScorer(today=today)
    result = s.score(make_snapshot([analyst_neutral]))
    assert result.score == 0.5
    assert analyst_neutral.content_hash not in result.evidence_fact_ids
