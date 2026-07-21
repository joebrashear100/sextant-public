"""End-to-end test for MVP graph: full topology against MNKD fixtures."""

from __future__ import annotations

from datetime import UTC, datetime

from finforge_core.enums import Recommendation as RecommendationDecision
from finforge_orchestration.graphs.mvp import MVPGraph, run_mvp
from finforge_store.db import EvidenceStore
from finforge_store.queries.asymmetric import latest_asymmetric_for_ticker
from finforge_store.queries.recommendations import get_recommendation, trace_provenance


def _store(tmp_path):  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


TODAY = datetime(2026, 5, 15, 12, tzinfo=UTC)


def test_mvp_runs_end_to_end(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    state = run_mvp("MNKD", store=store, correlation_id="mvp-test", today=TODAY)
    assert state.recommendation is not None
    assert state.recommendation.ticker == "MNKD"
    assert "analysts_complete" in state.notes
    assert "debate_complete" in state.notes
    store.close()


def test_mvp_persists_all_agent_runs(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    run_mvp("MNKD", store=store, today=TODAY)
    rows = store.conn.execute(
        "SELECT DISTINCT agent_name FROM agent_runs ORDER BY agent_name"
    ).fetchall()
    names = {r["agent_name"] for r in rows}
    assert {
        "fundamentals",
        "sentiment",
        "news",
        "technical",
        "bull_researcher",
        "bear_researcher",
        "trader",
        "risk_manager",
        "portfolio_manager",
    } <= names
    store.close()


def test_mvp_persists_rule_checks(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    run_mvp("MNKD", store=store, today=TODAY)
    n = store.conn.execute("SELECT COUNT(*) AS c FROM rule_checks").fetchone()["c"]
    assert n >= 6  # 6 default predicates


def test_mvp_provenance_chain_complete(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    state = run_mvp("MNKD", store=store, today=TODAY)
    assert state.recommendation is not None
    chain = trace_provenance(store, state.recommendation.recommendation_id)
    assert chain["recommendation"]["recommendation_id"] == state.recommendation.recommendation_id
    # 12 criterion scores from full scorecard
    assert len(chain["criteria"]) == 12
    store.close()


def test_mvp_idempotent_re_ingest(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    graph = MVPGraph(store=store, today=TODAY)
    graph.run("MNKD")
    n1 = store.conn.execute("SELECT COUNT(*) AS c FROM facts").fetchone()["c"]
    graph.run("MNKD")
    n2 = store.conn.execute("SELECT COUNT(*) AS c FROM facts").fetchone()["c"]
    assert n1 == n2  # facts table didn't grow on second run
    store.close()


def test_mvp_recommendation_persisted(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    state = run_mvp("MNKD", store=store, today=TODAY)
    assert state.recommendation is not None
    rebuilt = get_recommendation(store, state.recommendation.recommendation_id)
    assert rebuilt is not None
    assert rebuilt.decision == state.recommendation.decision
    store.close()


def test_mvp_persists_asymmetric_scorecard(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    state = run_mvp("MNKD", store=store, today=TODAY)
    assert state.asymmetric_scorecard is not None
    persisted = latest_asymmetric_for_ticker(store, "MNKD")
    assert persisted is not None
    assert persisted["total_points"] == state.asymmetric_scorecard.total_points
    store.close()


def test_mvp_decision_tracks_deployability(tmp_path) -> None:  # type: ignore[no-untyped-def]
    # Mechanical-only MNKD has no binary catalyst fact -> not deployable -> AVOID.
    store = _store(tmp_path)
    mechanical = run_mvp("MNKD", store=store, today=TODAY)
    assert mechanical.asymmetric_scorecard is not None
    assert mechanical.asymmetric_scorecard.deployable is False
    assert mechanical.recommendation is not None
    assert mechanical.recommendation.decision == RecommendationDecision.AVOID
    store.close()

    # A full analyst overlay clears every gate -> deployable -> STRONG_BUY.
    store2 = _store(tmp_path / "two")
    overlay = {
        "MNKD": {
            "p_favorable": 0.92,
            "structural_floor_pct": 0.45,
            "mispricing_source": "unrelated",
            "catalyst_days_out": 120,
            "avg_dollar_volume": 50_000_000.0,
            "has_independent_precedent": True,
            "has_primary_evidence": True,
            "has_secondary_evidence": True,
            "has_institutional_tailwind": True,
            "has_alignment_signal": True,
            "kelly_fraction": 0.6,
        }
    }
    graph = MVPGraph(store=store2, today=TODAY, overlay=overlay)
    state = graph.run("MNKD")
    assert state.asymmetric_scorecard is not None
    assert state.asymmetric_scorecard.deployable is True
    assert state.recommendation is not None
    assert state.recommendation.decision == RecommendationDecision.STRONG_BUY
    assert state.recommendation.target_size_pct == 0.02
    store2.close()
