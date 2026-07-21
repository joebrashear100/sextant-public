"""Backtest replay tests."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from finforge_backtest.calibration import calibration_report
from finforge_backtest.replay import export_replay_json, replay_facts_at, replay_scoring
from finforge_core.models.facts import Quote
from finforge_core.models.scoring import CriterionScore, ScorecardRun
from finforge_store.db import EvidenceStore
from finforge_store.writers.facts import write_fact
from finforge_store.writers.scoring import write_scorecard_run


def _store(tmp_path):  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def test_replay_empty_returns_empty(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    assert replay_scoring(store, "MNKD") == []
    store.close()


def test_replay_returns_persisted_runs(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    sr = ScorecardRun(
        scorecard_run_id=str(uuid.uuid4()),
        ticker="MNKD",
        criterion_scores=[
            CriterionScore(
                criterion_id=8,
                criterion_name="catalyst_rich",
                score=0.5,
                confidence=1.0,
                evidence_fact_ids=[],
                rubric_version="v1",
                rationale="r",
            )
        ],
        aggregate_score=0.5,
    )
    write_scorecard_run(store, sr)
    history = replay_scoring(store, "MNKD")
    assert len(history) == 1
    assert history[0].aggregate_score == 0.5
    store.close()


def test_export_replay_json(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    text = export_replay_json(store, "MNKD")
    assert '"history"' in text
    store.close()


def test_calibration_report_empty(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    r = calibration_report(store)
    assert r.sample_size == 0
    assert r.resolved_size == 0
    assert r.overall_brier_score is None
    assert "min_sample" in r.notes[0]
    store.close()


def test_replay_facts_at_filters_by_observed_at(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    early = Quote(
        ticker="MNKD",
        source="x:y",
        fetched_at=datetime(2025, 1, 1, tzinfo=UTC),
        observed_at=datetime(2025, 1, 1, tzinfo=UTC),
        price=Decimal("4"),
    )
    late = Quote(
        ticker="MNKD",
        source="x:y",
        fetched_at=datetime(2026, 1, 1, tzinfo=UTC),
        observed_at=datetime(2026, 1, 1, tzinfo=UTC),
        price=Decimal("5"),
    )
    write_fact(store, early)
    write_fact(store, late)
    cutoff = datetime(2025, 6, 1, tzinfo=UTC)
    visible = replay_facts_at(store, "MNKD", cutoff)
    assert len(visible) == 1
    assert visible[0].price == Decimal("4")
    store.close()
