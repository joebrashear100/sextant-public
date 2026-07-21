"""Phase 4: the evolutionary layer - breed mutations from confirmed structures."""

from __future__ import annotations

from datetime import UTC, datetime

from finforge_orchestration.evolution import evolve_population
from finforge_store.db import EvidenceStore
from finforge_store.queries.hypotheses import all_hypotheses
from finforge_store.writers.hypotheses import (
    replace_structure_confirmations,
    upsert_hypothesis,
)

NOW = datetime(2026, 7, 3, 12, tzinfo=UTC)


def _store(tmp_path) -> EvidenceStore:  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def _persist(
    store: EvidenceStore,
    hid: str,
    features: list[str],
    *,
    route: str = "catalyst_discovery",
    edge: str = "structural_floor",
) -> None:
    upsert_hypothesis(
        store,
        hypothesis_id=hid,
        name=f"hyp {hid}",
        thesis="because",
        edge_source=edge,
        catalyst_gated=route == "catalyst_discovery",
        origin="llm",
        generation=0,
        parent_id=None,
        structure_features=features,
        route=route,
        created_at=NOW.isoformat(),
    )


def _confirm(store: EvidenceStore, feature: str) -> None:
    replace_structure_confirmations(
        store, [(feature, 12, 11, 0.003, True, 0.05, 1, NOW.isoformat())]
    )


def test_no_confirmed_structures_breeds_nothing(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _persist(store, "h1", ["catalyst:merger_close", "catalyst_gated", "floor_gated"])
    report = evolve_population(store, now=NOW)
    assert report.children == []
    assert report.parents == []
    store.close()


def test_confirmed_parent_is_bred(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _persist(
        store,
        "h1",
        ["catalyst:merger_close", "catalyst_gated", "floor_gated", "edge:structural_floor"],
    )
    _confirm(store, "floor_gated")
    report = evolve_population(store, now=NOW)

    assert report.parents == ["h1"]
    assert len(report.children) >= 1
    # Children are persisted as mutations with a parent link and higher generation.
    hyps = {h["hypothesis_id"]: h for h in all_hypotheses(store)}
    child_rows = [h for h in hyps.values() if h["origin"] == "mutation"]
    assert child_rows
    for c in child_rows:
        assert c["parent_id"] == "h1"
        assert c["generation"] == 1
    store.close()


def test_mechanical_parent_not_bred(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _persist(
        store,
        "mech",
        ["mechanical", "strategy:rsi2_meanrev", "edge:technical_reversion"],
        route="mechanical_lab",
        edge="technical_reversion",
    )
    _confirm(store, "strategy:rsi2_meanrev")
    report = evolve_population(store, now=NOW)
    assert report.parents == []  # mechanical structures are not bred
    assert report.children == []
    store.close()


def test_options_positioning_parent_is_bred(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _persist(
        store,
        "op1",
        ["iv_rank_gated", "mechanical", "edge:options_positioning"],
        route="options_positioning",
        edge="options_positioning",
    )
    _confirm(store, "iv_rank_gated")
    report = evolve_population(store, now=NOW)

    assert report.parents == ["op1"]
    assert len(report.children) >= 1
    hyps = {h["hypothesis_id"]: h for h in all_hypotheses(store)}
    child_rows = [h for h in hyps.values() if h["origin"] == "mutation"]
    assert child_rows
    for c in child_rows:
        assert c["parent_id"] == "op1"
        assert c["route"] == "options_positioning"
        assert c["catalyst_gated"] == 0
    store.close()


def test_evolution_is_idempotent(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _persist(
        store,
        "h1",
        ["catalyst:merger_close", "catalyst_gated", "floor_gated", "edge:structural_floor"],
    )
    _confirm(store, "floor_gated")
    first = evolve_population(store, now=NOW)
    count_after_first = len(all_hypotheses(store))
    second = evolve_population(store, now=NOW)
    assert set(second.children) == set(first.children)
    assert len(all_hypotheses(store)) == count_after_first  # no duplication
    store.close()
