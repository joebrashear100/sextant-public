"""Tests for criterion 8 — Catalyst-rich (deterministic)."""

from __future__ import annotations

from datetime import datetime, timedelta

from finforge_core.models.facts import Catalyst, Filing, Quote
from finforge_core.protocols import Scorer
from finforge_scorer.criterion_08_catalyst_rich import (
    CRITERION_ID,
    CRITERION_NAME,
    CatalystRichScorer,
)


def test_scorer_protocol_compliance(today: datetime) -> None:
    s: Scorer = CatalystRichScorer(today=today)
    assert s.criterion_id == CRITERION_ID
    assert s.criterion_name == CRITERION_NAME


def test_zero_facts_returns_zero(today: datetime, quote: Quote, make_snapshot) -> None:  # type: ignore[no-untyped-def]
    s = CatalystRichScorer(today=today)
    result = s.score(make_snapshot([quote]))
    assert result.score == 0.0
    assert result.confidence == 1.0
    assert result.evidence_fact_ids == []


def test_one_upcoming_catalyst(  # type: ignore[no-untyped-def]
    today: datetime, upcoming_catalyst: Catalyst, quote: Quote, make_snapshot
) -> None:
    s = CatalystRichScorer(today=today)
    result = s.score(make_snapshot([quote, upcoming_catalyst]))
    assert 0.32 < result.score < 0.34
    assert upcoming_catalyst.content_hash in result.evidence_fact_ids


def test_far_future_catalyst_excluded(  # type: ignore[no-untyped-def]
    today: datetime, far_future_catalyst: Catalyst, make_snapshot
) -> None:
    s = CatalystRichScorer(today=today)
    result = s.score(make_snapshot([far_future_catalyst]))
    assert result.score == 0.0


def test_recent_8k_counts(today: datetime, recent_8k: Filing, make_snapshot) -> None:  # type: ignore[no-untyped-def]
    s = CatalystRichScorer(today=today)
    result = s.score(make_snapshot([recent_8k]))
    assert 0.16 < result.score < 0.18
    assert recent_8k.content_hash in result.evidence_fact_ids


def test_stale_8k_excluded(today: datetime, stale_8k: Filing, make_snapshot) -> None:  # type: ignore[no-untyped-def]
    s = CatalystRichScorer(today=today)
    result = s.score(make_snapshot([stale_8k]))
    assert result.score == 0.0


def test_score_capped_at_one(today: datetime, make_snapshot) -> None:  # type: ignore[no-untyped-def]
    catalysts = [
        Catalyst(
            ticker="MNKD",
            source="x",
            fetched_at=today,
            observed_at=today,
            catalyst_type="earnings",  # type: ignore[arg-type]
            expected_date=(today + timedelta(days=i + 1)).date(),
        )
        for i in range(10)
    ]
    s = CatalystRichScorer(today=today)
    result = s.score(make_snapshot(catalysts))
    assert result.score == 1.0


def test_rationale_describes_counts(  # type: ignore[no-untyped-def]
    today: datetime,
    upcoming_catalyst: Catalyst,
    recent_8k: Filing,
    make_snapshot,
) -> None:
    s = CatalystRichScorer(today=today)
    result = s.score(make_snapshot([upcoming_catalyst, recent_8k]))
    assert "1 upcoming catalysts" in result.rationale
    assert "1 8-K filings" in result.rationale


def test_rubric_version_is_set(today: datetime, make_snapshot) -> None:  # type: ignore[no-untyped-def]
    s = CatalystRichScorer(today=today)
    result = s.score(make_snapshot([]))
    assert result.rubric_version.startswith("v1")
