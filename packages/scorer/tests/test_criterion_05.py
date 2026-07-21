"""Tests for criterion 5 — Thesis specificity (deterministic stub)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from finforge_core.models.portfolio import Position
from finforge_core.protocols import Scorer
from finforge_scorer.criterion_05_thesis_specificity import (
    CRITERION_ID,
    CRITERION_NAME,
    ThesisSpecificityScorer,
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
    s: Scorer = ThesisSpecificityScorer()
    assert s.criterion_id == CRITERION_ID
    assert s.criterion_name == CRITERION_NAME


def test_no_positions_returns_zero(
    make_full_snapshot: SnapshotFullFactory,
) -> None:
    s = ThesisSpecificityScorer()
    result = s.score(make_full_snapshot([], [], None))
    assert result.score == 0.0
    assert "no positions" in result.rationale


def test_short_thesis_scores_low(
    make_full_snapshot: SnapshotFullFactory,
) -> None:
    p = Position(ticker="MNKD", thesis="x" * 20)
    s = ThesisSpecificityScorer()
    result = s.score(make_full_snapshot([], [p], None))
    assert result.score == 0.1
    assert "20 chars" in result.rationale


def test_long_thesis_caps_at_one(
    make_full_snapshot: SnapshotFullFactory,
) -> None:
    p = Position(ticker="MNKD", thesis="x" * 500)
    s = ThesisSpecificityScorer()
    result = s.score(make_full_snapshot([], [p], None))
    assert result.score == 1.0


def test_picks_longest_thesis(
    make_full_snapshot: SnapshotFullFactory,
) -> None:
    p1 = Position(ticker="MNKD", thesis="x" * 50)
    p2 = Position(ticker="MNKD", thesis="x" * 150)
    s = ThesisSpecificityScorer()
    result = s.score(make_full_snapshot([], [p1, p2], None))
    assert result.score == 0.75


def test_empty_thesis_scores_zero_with_positions(
    make_full_snapshot: SnapshotFullFactory,
) -> None:
    p = Position(ticker="MNKD", thesis="")
    s = ThesisSpecificityScorer()
    result = s.score(make_full_snapshot([], [p], None))
    assert result.score == 0.0
    assert "0 chars" in result.rationale
