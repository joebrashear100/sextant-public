"""Tests for criterion 6 — Diversification fit (positions/metadata-driven)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from finforge_core.models.portfolio import Position
from finforge_core.protocols import Scorer
from finforge_scorer.criterion_06_diversification_fit import (
    CRITERION_ID,
    CRITERION_NAME,
    DiversificationFitScorer,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from finforge_core.models.facts import Fact
    from finforge_core.models.state import TradingStateSnapshot

    SnapshotFactory = Callable[[Sequence[Fact]], TradingStateSnapshot]
    SnapshotFullFactory = Callable[
        [Sequence[Fact], Sequence[Position], dict[str, object] | None],
        TradingStateSnapshot,
    ]


def test_scorer_protocol_compliance() -> None:
    s: Scorer = DiversificationFitScorer()
    assert s.criterion_id == CRITERION_ID
    assert s.criterion_name == CRITERION_NAME


def test_no_context_no_positions_is_neutral_low_confidence(
    make_snapshot: SnapshotFactory,
) -> None:
    s = DiversificationFitScorer()
    result = s.score(make_snapshot([]))
    assert result.score == 0.5
    assert result.confidence == 0.2
    assert result.evidence_fact_ids == []


def test_metadata_context_is_authoritative(
    make_full_snapshot: SnapshotFullFactory,
) -> None:
    s = DiversificationFitScorer()
    state = make_full_snapshot(
        [], (), {"diversification_context": {"fit_score": 0.85, "basis": "low corr"}}
    )
    result = s.score(state)
    assert result.score == 0.85
    assert result.confidence == 0.6
    assert "low corr" in result.rationale


def test_metadata_context_is_clamped(
    make_full_snapshot: SnapshotFullFactory,
) -> None:
    s = DiversificationFitScorer()
    state = make_full_snapshot([], (), {"diversification_context": {"fit_score": 1.7}})
    assert s.score(state).score == 1.0


def test_concentrated_book_scores_low(
    make_full_snapshot: SnapshotFullFactory,
) -> None:
    # One position at 100% of book -> HHI 1.0 -> fit 0.0.
    s = DiversificationFitScorer()
    positions = [Position(ticker="MNKD", current_size_pct=1.0)]
    result = s.score(make_full_snapshot([], positions, None))
    assert result.score == pytest.approx(0.0)
    assert result.confidence == 0.5


def test_diversified_book_scores_high(
    make_full_snapshot: SnapshotFullFactory,
) -> None:
    # Five equal 20% positions -> HHI 0.2 -> fit 0.8.
    s = DiversificationFitScorer()
    positions = [Position(ticker=f"T{i}", current_size_pct=0.2) for i in range(5)]
    result = s.score(make_full_snapshot([], positions, None))
    assert result.score == pytest.approx(0.8)
    assert result.confidence == 0.5
