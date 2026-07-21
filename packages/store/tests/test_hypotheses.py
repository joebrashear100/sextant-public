"""Hypothesis + structure-edge store layer: migration, writers, feature aggregation."""

from __future__ import annotations

from finforge_store.db import EvidenceStore
from finforge_store.queries.hypotheses import (
    all_hypotheses,
    all_structure_edges,
    feature_edge_weights,
    resolved_outcomes_by_structure_feature,
)
from finforge_store.writers.hypotheses import (
    set_outcome_hypothesis,
    upsert_hypothesis,
    upsert_structure_edge,
)
from finforge_store.writers.orders import write_order
from finforge_store.writers.outcomes import record_prediction, set_catalyst_resolution

NOW = "2026-07-01T10:00:00+00:00"


def _store(tmp_path) -> EvidenceStore:  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def _persist_hypothesis(
    store: EvidenceStore, hid: str, features: list[str], *, catalyst_gated: bool = True
) -> None:
    upsert_hypothesis(
        store,
        hypothesis_id=hid,
        name=f"hyp {hid}",
        thesis="because",
        edge_source="structural_floor",
        catalyst_gated=catalyst_gated,
        origin="llm",
        generation=0,
        parent_id=None,
        structure_features=features,
        route="catalyst_discovery",
        created_at=NOW,
    )


def _graded_outcome(
    store: EvidenceStore, order_id: str, resolution: str, *, hypothesis_id: str | None
) -> None:
    write_order(
        store,
        order_id=order_id,
        client_order_id=f"c-{order_id}",
        broker_order_id=f"b-{order_id}",
        ticker=order_id.upper(),
        side="buy",
        notional_usd=1000,
        status="accepted",
        submitted_at=NOW,
    )
    record_prediction(
        store,
        order_id=order_id,
        ticker=order_id.upper(),
        asym_run_id=None,
        predicted_p=0.8,
        upside_to_target_pct=0.8,
        downside_to_floor_pct=0.5,
        predicted_ev_pct=50.0,
        total_points=8,
        catalyst_type="merger_close",
        catalyst_expected_date="2026-09-01",
        criteria=[(1, "p_favorable", 3, 3)],
    )
    if hypothesis_id is not None:
        set_outcome_hypothesis(store, order_id=order_id, hypothesis_id=hypothesis_id)
    set_catalyst_resolution(store, order_id=order_id, resolution=resolution, reconciled_at=NOW)


def test_migration_0006_creates_tables_and_column(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    tables = {
        r["name"] for r in store.conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    assert {"hypotheses", "learned_structure_edge"} <= tables
    cols = {r["name"] for r in store.conn.execute("PRAGMA table_info(order_outcomes)")}
    assert "hypothesis_id" in cols
    applied = {r["version"] for r in store.conn.execute("SELECT version FROM schema_migrations")}
    assert "0006_hypotheses.sql" in applied
    store.close()


def test_migration_0007_creates_confirmation_tables_and_regime(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    tables = {
        r["name"] for r in store.conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    assert {"structure_confirmations", "structure_decay_flags"} <= tables
    cols = {r["name"] for r in store.conn.execute("PRAGMA table_info(order_outcomes)")}
    assert "regime_label" in cols
    store.close()


def test_upsert_hypothesis_roundtrip_and_idempotent(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _persist_hypothesis(store, "abc123", ["floor_gated", "catalyst:merger_close"])
    rows = all_hypotheses(store)
    assert len(rows) == 1
    assert rows[0]["hypothesis_id"] == "abc123"
    assert rows[0]["route"] == "catalyst_discovery"
    # Re-persist same id with a new name => replaced in place, not duplicated.
    upsert_hypothesis(
        store,
        hypothesis_id="abc123",
        name="renamed",
        thesis="because",
        edge_source="structural_floor",
        catalyst_gated=True,
        origin="llm",
        generation=1,
        parent_id="parent",
        structure_features=["floor_gated"],
        route="catalyst_discovery",
        created_at=NOW,
    )
    rows = all_hypotheses(store)
    assert len(rows) == 1
    assert rows[0]["name"] == "renamed"
    assert rows[0]["generation"] == 1
    store.close()


def test_structure_feature_aggregation_credits_every_feature(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    # Two hypotheses sharing 'floor_gated'; one also 'insider_confirmed'.
    _persist_hypothesis(store, "h1", ["floor_gated", "insider_confirmed"])
    _persist_hypothesis(store, "h2", ["floor_gated"])
    _graded_outcome(store, "o1", "favorable", hypothesis_id="h1")
    _graded_outcome(store, "o2", "unfavorable", hypothesis_id="h1")
    _graded_outcome(store, "o3", "favorable", hypothesis_id="h2")
    # An outcome with no hypothesis link contributes to no feature.
    _graded_outcome(store, "o4", "favorable", hypothesis_id=None)

    grouped = {f: (n, k) for f, n, k in resolved_outcomes_by_structure_feature(store)}
    # floor_gated (on h1 + h2): o1(fav) + o2(unf) + o3(fav) => n=3, k=2
    assert grouped["floor_gated"] == (3, 2)
    # insider_confirmed (only on h1): o1(fav) + o2(unf) => n=2, k=1
    assert grouped["insider_confirmed"] == (2, 1)
    store.close()


def test_inconclusive_and_pending_excluded_from_features(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _persist_hypothesis(store, "h1", ["floor_gated"])
    _graded_outcome(store, "o1", "favorable", hypothesis_id="h1")
    _graded_outcome(store, "o2", "inconclusive", hypothesis_id="h1")
    grouped = {f: (n, k) for f, n, k in resolved_outcomes_by_structure_feature(store)}
    assert grouped["floor_gated"] == (1, 1)  # inconclusive dropped
    store.close()


def test_record_prediction_persists_hypothesis_id(tmp_path) -> None:  # type: ignore[no-untyped-def]
    # Phase 1: the placement path stamps hypothesis_id directly at prediction time
    # (distinct from the set_outcome_hypothesis UPDATE seam). The FK requires the
    # hypothesis to exist first - which it always does in the real loop.
    store = _store(tmp_path)
    _persist_hypothesis(store, "hyp-xyz", ["catalyst:merger_close", "floor_gated"])
    write_order(
        store,
        order_id="o1",
        client_order_id="c1",
        broker_order_id="b1",
        ticker="AAA",
        side="buy",
        notional_usd=1000,
        status="accepted",
        submitted_at=NOW,
    )
    record_prediction(
        store,
        order_id="o1",
        ticker="AAA",
        asym_run_id=None,
        predicted_p=0.8,
        upside_to_target_pct=0.8,
        downside_to_floor_pct=0.5,
        predicted_ev_pct=50.0,
        total_points=8,
        catalyst_type="merger_close",
        catalyst_expected_date="2026-09-01",
        criteria=[(1, "p", 3, 3)],
        hypothesis_id="hyp-xyz",
    )
    row = store.conn.execute(
        "SELECT hypothesis_id FROM order_outcomes WHERE order_id = 'o1'"
    ).fetchone()
    assert row["hypothesis_id"] == "hyp-xyz"
    store.close()


def test_structure_edge_upsert_and_weights(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    upsert_structure_edge(
        store,
        feature="floor_gated",
        n_resolved=8,
        n_favorable=6,
        prior_mean=0.5,
        posterior_p=0.62,
        updated_at=NOW,
    )
    assert feature_edge_weights(store) == {"floor_gated": 0.62}
    rows = all_structure_edges(store)
    assert rows[0]["feature"] == "floor_gated"
    assert rows[0]["n_favorable"] == 6
    # Idempotent replace.
    upsert_structure_edge(
        store,
        feature="floor_gated",
        n_resolved=10,
        n_favorable=8,
        prior_mean=0.5,
        posterior_p=0.7,
        updated_at=NOW,
    )
    assert feature_edge_weights(store) == {"floor_gated": 0.7}
    assert len(all_structure_edges(store)) == 1
    store.close()
