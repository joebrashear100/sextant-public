"""Tests for criterion 4 — Invalidation clarity (deterministic stub)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from finforge_core.models.portfolio import Position
from finforge_core.protocols import Scorer
from finforge_scorer.criterion_04_invalidation_clarity import (
    CRITERION_ID,
    CRITERION_NAME,
    InvalidationClarityScorer,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from finforge_core.models.facts import Fact
    from finforge_core.models.state import TradingStateSnapshot

    SnapshotFullFactory = Callable[
        [Sequence[Fact], Sequence[Position], dict[str, object] | None],
        TradingStateSnapshot,
    ]


def test_scorer_protocol_compliance() -> None:
    s: Scorer = InvalidationClarityScorer()
    assert s.criterion_id == CRITERION_ID
    assert s.criterion_name == CRITERION_NAME


def test_no_positions_returns_zero(
    make_full_snapshot: SnapshotFullFactory,
) -> None:
    s = InvalidationClarityScorer()
    result = s.score(make_full_snapshot([], [], None))
    assert result.score == 0.0
    assert "0 position(s)" in result.rationale


def test_position_with_invalidation_scores_one(
    position_with_invalidation: Position,
    make_full_snapshot: SnapshotFullFactory,
) -> None:
    s = InvalidationClarityScorer()
    result = s.score(make_full_snapshot([], [position_with_invalidation], None))
    assert result.score == 1.0
    assert "1 position(s) carry a written invalidation" in result.rationale


def test_position_without_invalidation_scores_zero(
    position_no_invalidation: Position,
    make_full_snapshot: SnapshotFullFactory,
) -> None:
    s = InvalidationClarityScorer()
    result = s.score(make_full_snapshot([], [position_no_invalidation], None))
    assert result.score == 0.0
    assert "none carry a written invalidation" in result.rationale


def test_whitespace_only_invalidation_treated_as_empty(
    make_full_snapshot: SnapshotFullFactory,
) -> None:
    p = Position(ticker="MNKD", invalidation="   ")
    s = InvalidationClarityScorer()
    result = s.score(make_full_snapshot([], [p], None))
    assert result.score == 0.0


def test_mixed_positions_score_one_if_any_present(
    position_with_invalidation: Position,
    position_no_invalidation: Position,
    make_full_snapshot: SnapshotFullFactory,
) -> None:
    s = InvalidationClarityScorer()
    state = make_full_snapshot([], [position_no_invalidation, position_with_invalidation], None)
    result = s.score(state)
    assert result.score == 1.0
