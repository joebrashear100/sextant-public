"""End-to-end test for POC graph: ingest -> score -> analyst -> recommend."""

from __future__ import annotations

from datetime import UTC, datetime

from finforge_core.enums import Recommendation as RecommendationDecision
from finforge_orchestration.graphs.poc import POCGraph, run_poc
from finforge_store.db import EvidenceStore
from finforge_store.queries.recommendations import get_recommendation, trace_provenance


def _store(tmp_path):  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def test_run_produces_recommendation(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    graph = POCGraph(store=store, today=today)
    state = graph.run("MNKD", correlation_id="test-corr-1")
    assert state.recommendation is not None
    assert state.recommendation.ticker == "MNKD"
    assert state.recommendation.decision in {
        RecommendationDecision.HOLD,
        RecommendationDecision.AVOID,
    }
    store.close()


def test_run_writes_facts_idempotently(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    graph = POCGraph(store=store, today=today)
    graph.run("MNKD", correlation_id="c1")
    fact_count_after_first = store.conn.execute(
        "SELECT COUNT(*) AS c FROM facts WHERE ticker = ?", ("MNKD",)
    ).fetchone()["c"]
    graph.run("MNKD", correlation_id="c2")
    fact_count_after_second = store.conn.execute(
        "SELECT COUNT(*) AS c FROM facts WHERE ticker = ?", ("MNKD",)
    ).fetchone()["c"]
    assert fact_count_after_first == fact_count_after_second
    store.close()


def test_provenance_chain_complete(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    state = run_poc("MNKD", store=store, correlation_id="c", today=today)
    assert state.recommendation is not None
    chain = trace_provenance(store, state.recommendation.recommendation_id)
    assert chain["recommendation"]["recommendation_id"] == state.recommendation.recommendation_id
    assert chain["scorecard_run"]["scorecard_run_id"] is not None
    assert len(chain["criteria"]) >= 1
    crit_8 = next(c for c in chain["criteria"] if c["criterion_id"] == 8)
    # Catalyst PDUFA + 3 8-Ks were ingested.
    assert len(crit_8["evidence"]) >= 1
    store.close()


def test_recommendation_persisted_in_store(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    state = run_poc("MNKD", store=store, today=today)
    assert state.recommendation is not None
    rebuilt = get_recommendation(store, state.recommendation.recommendation_id)
    assert rebuilt is not None
    assert rebuilt.ticker == "MNKD"
    store.close()


def test_correlation_id_propagated(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    state = run_poc("MNKD", store=store, correlation_id="tracer-xyz", today=today)
    assert state.correlation_id == "tracer-xyz"
    assert state.recommendation is not None
    assert state.recommendation.correlation_id == "tracer-xyz"
    store.close()


def test_cross_check_recorded(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    run_poc("MNKD", store=store, today=today)
    cc_count = store.conn.execute("SELECT COUNT(*) AS c FROM cross_checks").fetchone()["c"]
    assert cc_count >= 1
    store.close()
