"""Tests for criterion 3 — Position sizing (deterministic)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from finforge_core.protocols import Scorer
from finforge_scorer.criterion_03_position_sizing import (
    CRITERION_ID,
    CRITERION_NAME,
    PositionSizingScorer,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from finforge_core.models.facts import Fact
    from finforge_core.models.portfolio import Position
    from finforge_core.models.state import TradingStateSnapshot

    SnapshotFullFactory = Callable[
        [Sequence[Fact], Sequence[Position], dict[str, object] | None],
        TradingStateSnapshot,
    ]


def test_scorer_protocol_compliance() -> None:
    s: Scorer = PositionSizingScorer()
    assert s.criterion_id == CRITERION_ID
    assert s.criterion_name == CRITERION_NAME


def test_tight_size_scores_full(
    make_full_snapshot: SnapshotFullFactory,
) -> None:
    s = PositionSizingScorer()
    state = make_full_snapshot([], [], {"target_size_pct": 0.04})
    result = s.score(state)
    assert result.score == 1.0
    assert "tight" in result.rationale


def test_medium_size_scores_seven(
    make_full_snapshot: SnapshotFullFactory,
) -> None:
    s = PositionSizingScorer()
    state = make_full_snapshot([], [], {"target_size_pct": 0.08})
    result = s.score(state)
    assert result.score == 0.7
    assert "medium" in result.rationale


def test_loose_size_scores_three(
    make_full_snapshot: SnapshotFullFactory,
) -> None:
    s = PositionSizingScorer()
    state = make_full_snapshot([], [], {"target_size_pct": 0.25})
    result = s.score(state)
    assert result.score == 0.3
    assert "loose" in result.rationale


def test_missing_metadata_returns_unknown(
    make_full_snapshot: SnapshotFullFactory,
) -> None:
    s = PositionSizingScorer()
    state = make_full_snapshot([], [], {})
    result = s.score(state)
    assert result.score == 0.5
    assert result.rationale == "no target size in state"


def test_non_numeric_metadata_returns_unknown(
    make_full_snapshot: SnapshotFullFactory,
) -> None:
    s = PositionSizingScorer()
    state = make_full_snapshot([], [], {"target_size_pct": "five percent"})
    result = s.score(state)
    assert result.score == 0.5


def test_boundary_at_five_percent_is_tight(
    make_full_snapshot: SnapshotFullFactory,
) -> None:
    s = PositionSizingScorer()
    state = make_full_snapshot([], [], {"target_size_pct": 0.05})
    result = s.score(state)
    assert result.score == 1.0


def test_boundary_at_ten_percent_is_medium(
    make_full_snapshot: SnapshotFullFactory,
) -> None:
    s = PositionSizingScorer()
    state = make_full_snapshot([], [], {"target_size_pct": 0.10})
    result = s.score(state)
    assert result.score == 0.7
