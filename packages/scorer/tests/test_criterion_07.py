"""Tests for criterion 7 — Macro alignment (deterministic stub)."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING

from finforge_core.models.facts import FundamentalMetric
from finforge_core.protocols import Scorer
from finforge_scorer.criterion_07_macro_alignment import (
    CRITERION_ID,
    CRITERION_NAME,
    MacroAlignmentScorer,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from finforge_core.models.facts import Fact
    from finforge_core.models.state import TradingStateSnapshot

    SnapshotFactory = Callable[[Sequence[Fact]], TradingStateSnapshot]


def test_scorer_protocol_compliance() -> None:
    s: Scorer = MacroAlignmentScorer()
    assert s.criterion_id == CRITERION_ID
    assert s.criterion_name == CRITERION_NAME


def test_no_fred_metric_returns_low(
    make_snapshot: SnapshotFactory,
) -> None:
    s = MacroAlignmentScorer()
    result = s.score(make_snapshot([]))
    assert result.score == 0.3


def test_positive_fred_metric_scores_high(
    fred_metric_positive: FundamentalMetric,
    make_snapshot: SnapshotFactory,
) -> None:
    s = MacroAlignmentScorer()
    result = s.score(make_snapshot([fred_metric_positive]))
    assert result.score == 0.7
    assert fred_metric_positive.content_hash in result.evidence_fact_ids


def test_zero_value_fred_metric_excluded(
    fred_metric_zero: FundamentalMetric,
    make_snapshot: SnapshotFactory,
) -> None:
    s = MacroAlignmentScorer()
    result = s.score(make_snapshot([fred_metric_zero]))
    assert result.score == 0.3
    assert fred_metric_zero.content_hash not in result.evidence_fact_ids


def test_non_fred_metric_excluded(
    today: datetime,
    make_snapshot: SnapshotFactory,
) -> None:
    metric = FundamentalMetric(
        ticker="MNKD",
        source="finnhub:fundamentals",
        fetched_at=today,
        observed_at=today - timedelta(days=1),
        metric_name="PE_ratio",
        metric_value=Decimal("12.0"),
        period="TTM",
    )
    s = MacroAlignmentScorer()
    result = s.score(make_snapshot([metric]))
    assert result.score == 0.3


def test_rationale_mentions_count(
    fred_metric_positive: FundamentalMetric,
    make_snapshot: SnapshotFactory,
) -> None:
    s = MacroAlignmentScorer()
    result = s.score(make_snapshot([fred_metric_positive]))
    assert "1 FRED metric" in result.rationale
