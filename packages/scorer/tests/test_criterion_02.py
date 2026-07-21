"""Tests for criterion 2 — Payoff asymmetry (deterministic)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from finforge_core.enums import CatalystType
from finforge_core.models.facts import Catalyst
from finforge_core.protocols import Scorer
from finforge_scorer.criterion_02_payoff_asymmetry import (
    CRITERION_ID,
    CRITERION_NAME,
    PayoffAsymmetryScorer,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from finforge_core.models.facts import Fact
    from finforge_core.models.state import TradingStateSnapshot

    SnapshotFactory = Callable[[Sequence[Fact]], TradingStateSnapshot]


def _binary(today: datetime, days: int) -> Catalyst:
    return Catalyst(
        ticker="MNKD",
        source="biopharmcatalyst:scrape",
        fetched_at=today,
        observed_at=today,
        catalyst_type=CatalystType.PDUFA,
        expected_date=(today + timedelta(days=days)).date(),
        binary=True,
    )


def test_scorer_protocol_compliance(today: datetime) -> None:
    s: Scorer = PayoffAsymmetryScorer(today=today)
    assert s.criterion_id == CRITERION_ID
    assert s.criterion_name == CRITERION_NAME


def test_no_binary_catalysts_returns_floor(today: datetime, make_snapshot: SnapshotFactory) -> None:
    s = PayoffAsymmetryScorer(today=today)
    result = s.score(make_snapshot([]))
    assert result.score == 0.2
    assert result.evidence_fact_ids == []


def test_one_binary_catalyst(today: datetime, make_snapshot: SnapshotFactory) -> None:
    cat = _binary(today, days=20)
    s = PayoffAsymmetryScorer(today=today)
    result = s.score(make_snapshot([cat]))
    assert result.score == 0.6
    assert cat.content_hash in result.evidence_fact_ids
    assert "1 upcoming binary catalyst" in result.rationale


def test_two_binary_catalysts_high(today: datetime, make_snapshot: SnapshotFactory) -> None:
    cats = [_binary(today, days=15), _binary(today, days=45)]
    s = PayoffAsymmetryScorer(today=today)
    result = s.score(make_snapshot(cats))
    assert result.score == 0.9
    assert all(c.content_hash in result.evidence_fact_ids for c in cats)


def test_far_future_binary_catalyst_excluded(
    today: datetime, make_snapshot: SnapshotFactory
) -> None:
    cat = _binary(today, days=200)
    s = PayoffAsymmetryScorer(today=today)
    result = s.score(make_snapshot([cat]))
    assert result.score == 0.2


def test_non_binary_catalyst_ignored(today: datetime, make_snapshot: SnapshotFactory) -> None:
    cat = Catalyst(
        ticker="MNKD",
        source="x",
        fetched_at=today,
        observed_at=today,
        catalyst_type=CatalystType.EARNINGS,
        expected_date=(today + timedelta(days=10)).date(),
        binary=False,
    )
    s = PayoffAsymmetryScorer(today=today)
    result = s.score(make_snapshot([cat]))
    assert result.score == 0.2
