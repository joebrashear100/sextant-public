"""Tests for criterion 11 — Valuation check (PE base + PEG/EV-EBITDA adjustments)."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING

import pytest
from finforge_core.models.facts import FundamentalMetric
from finforge_core.protocols import Scorer
from finforge_scorer.criterion_11_valuation_check import (
    CRITERION_ID,
    CRITERION_NAME,
    ValuationCheckScorer,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from finforge_core.models.facts import Fact
    from finforge_core.models.state import TradingStateSnapshot

    SnapshotFactory = Callable[[Sequence[Fact]], TradingStateSnapshot]


def _metric(today: datetime, name: str, value: float) -> FundamentalMetric:
    return FundamentalMetric(
        ticker="MNKD",
        source="finnhub:fundamentals",
        fetched_at=today,
        observed_at=today - timedelta(days=1),
        metric_name=name,
        metric_value=Decimal(str(value)),
        period="TTM",
    )


def test_scorer_protocol_compliance() -> None:
    s: Scorer = ValuationCheckScorer()
    assert s.criterion_id == CRITERION_ID
    assert s.criterion_name == CRITERION_NAME


def test_no_metrics_defaults_to_six(make_snapshot: SnapshotFactory) -> None:
    result = ValuationCheckScorer().score(make_snapshot([]))
    assert result.score == 0.6
    assert result.confidence == 0.6


def test_pe_buckets(today: datetime, make_snapshot: SnapshotFactory) -> None:
    s = ValuationCheckScorer()
    assert s.score(make_snapshot([_metric(today, "PE_ratio", 10.0)])).score == 0.6
    assert s.score(make_snapshot([_metric(today, "PE_ratio", 22.0)])).score == 0.5
    assert s.score(make_snapshot([_metric(today, "PE_ratio", 45.0)])).score == 0.3


def test_low_peg_lifts_score(today: datetime, make_snapshot: SnapshotFactory) -> None:
    # Fair PE 0.5 + PEG 0.8 (<1.0) -> 0.6.
    facts = [_metric(today, "PE_ratio", 22.0), _metric(today, "PEG", 0.8)]
    result = ValuationCheckScorer().score(make_snapshot(facts))
    assert result.score == pytest.approx(0.6)
    assert result.confidence == pytest.approx(0.7)  # 0.5 + 0.1*2


def test_rich_ev_ebitda_lowers_score(today: datetime, make_snapshot: SnapshotFactory) -> None:
    # Rich PE 0.3 + EV/EBITDA 25 (>20) -> 0.2.
    facts = [_metric(today, "PE_ratio", 45.0), _metric(today, "EV_EBITDA", 25.0)]
    result = ValuationCheckScorer().score(make_snapshot(facts))
    assert result.score == pytest.approx(0.2)


def test_score_clamped_to_unit_interval(today: datetime, make_snapshot: SnapshotFactory) -> None:
    # Cheap PE 0.6 + low PEG (+0.1) + low EV/EBITDA (+0.1) = 0.8, still <= 1.
    facts = [
        _metric(today, "PE_ratio", 10.0),
        _metric(today, "PEG", 0.5),
        _metric(today, "EV_EBITDA", 8.0),
    ]
    result = ValuationCheckScorer().score(make_snapshot(facts))
    assert result.score == pytest.approx(0.8)
    assert result.confidence == pytest.approx(0.8)  # 0.5 + 0.1*3


def test_metrics_cited_as_evidence(today: datetime, make_snapshot: SnapshotFactory) -> None:
    peg = _metric(today, "PEG", 1.2)  # between 1 and 2 -> no adjustment
    result = ValuationCheckScorer().score(make_snapshot([peg]))
    assert result.score == 0.6  # no PE -> base, PEG neutral
    assert peg.content_hash in result.evidence_fact_ids
