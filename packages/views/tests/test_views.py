"""View renderer tests."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from finforge_core.enums import Recommendation as RecommendationDecision
from finforge_core.models.scoring import CriterionScore, Recommendation, ScorecardRun
from finforge_store.db import EvidenceStore
from finforge_store.writers.recommendations import write_recommendation
from finforge_store.writers.scoring import write_scorecard_run
from finforge_views.positions import render_positions
from finforge_views.scorecard_runs import (
    render_recent_asymmetric_scorecards,
    render_recent_scorecards,
)
from finforge_views.trace import render_trace


def _store(tmp_path):  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def _seed_asymmetric(store: EvidenceStore, ticker: str = "MNKD") -> None:
    """Seed one deployable v2.0 run via raw SQL (keeps views tests self-contained)."""
    with store.transaction() as conn:
        conn.execute(
            "INSERT INTO asymmetric_scorecard_runs "
            "(run_id, ticker, rubric_version, total_points, deployable, deploy_band, "
            " size_low_usd, size_high_usd, filters_passed, disqualified, summary, run_at) "
            "VALUES (?, ?, '2.0', 12, 1, 'full', 1800, 2000, 1, 0, ?, '2026-06-30T00:00:00')",
            (f"asym-{ticker}", ticker, f"{ticker}: 12/12 - deployable at full size."),
        )
        conn.execute(
            "INSERT INTO asymmetric_criterion_points "
            "(run_id, criterion_id, name, earned, maximum, rationale) "
            "VALUES (?, 1, 'P(favorable resolution)', 3, 3, 'P=92%')",
            (f"asym-{ticker}",),
        )
        conn.execute(
            "INSERT INTO asymmetric_gates (run_id, kind, gate_id, name, triggered, rationale) "
            "VALUES (?, 'filter', 2, 'ADV >= $5M', 1, 'ADV $50M')",
            (f"asym-{ticker}",),
        )


def _seed(store: EvidenceStore) -> str:
    sr_id = str(uuid.uuid4())
    write_scorecard_run(
        store,
        ScorecardRun(
            scorecard_run_id=sr_id,
            ticker="MNKD",
            criterion_scores=[
                CriterionScore(
                    criterion_id=8,
                    criterion_name="catalyst_rich",
                    score=0.83,
                    confidence=1.0,
                    evidence_fact_ids=[],
                    rubric_version="v1",
                    rationale="3 catalysts in 90d",
                )
            ],
            aggregate_score=0.83,
        ),
    )
    rec_id = str(uuid.uuid4())
    write_recommendation(
        store,
        Recommendation(
            recommendation_id=rec_id,
            ticker="MNKD",
            decision=RecommendationDecision.HOLD,
            rationale="Catalyst-rich; await PDUFA",
            scorecard_run_id=sr_id,
            confidence=0.9,
            issued_at=datetime(2026, 5, 15, 12, tzinfo=UTC),
        ),
    )
    return rec_id


def test_render_positions_with_recommendation(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed(store)
    md = render_positions(store)
    assert "# Positions" in md
    assert "MNKD" in md
    assert "`hold`" in md
    store.close()


def test_render_positions_empty(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    md = render_positions(store)
    assert "# Positions" in md
    assert "No recommendations" in md
    store.close()


def test_render_trace_walks_chain(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    rec_id = _seed(store)
    md = render_trace(store, rec_id)
    assert "# Provenance" in md
    assert "## Scorecard run" in md
    assert "## Criteria" in md
    assert "catalyst_rich" in md
    assert "0.830" in md
    store.close()


def test_render_recent_scorecards(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed(store)
    md = render_recent_scorecards(store, limit=5)
    assert "# Recent scorecard runs" in md
    assert "MNKD" in md
    store.close()


def test_render_recent_asymmetric_empty(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    md = render_recent_asymmetric_scorecards(store)
    assert "No asymmetric scorecard runs yet" in md
    store.close()


def test_render_recent_asymmetric_populated(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_asymmetric(store)
    md = render_recent_asymmetric_scorecards(store)
    assert "v2.0 Asymmetric Scorecard runs" in md
    assert "MNKD" in md
    assert "12/12" in md
    assert "full" in md
    store.close()


def test_trace_includes_asymmetric_section(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    rec_id = _seed(store)
    _seed_asymmetric(store)
    md = render_trace(store, rec_id)
    assert "## v2.0 Asymmetric Scorecard" in md
    assert "12/12" in md
    assert "P(favorable resolution)" in md
    store.close()
