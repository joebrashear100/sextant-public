"""Hypothesis population + structure-edge view renderers."""

from __future__ import annotations

from finforge_store.db import EvidenceStore
from finforge_store.writers.hypotheses import (
    replace_decay_flags,
    replace_structure_confirmations,
    upsert_hypothesis,
    upsert_structure_edge,
)
from finforge_store.writers.promotions import record_promotion
from finforge_views.confirmed import render_confirmed
from finforge_views.decay import render_decay
from finforge_views.hypotheses import render_hypotheses
from finforge_views.shelf import render_shelf
from finforge_views.structure_edge import render_structure_edge

NOW = "2026-07-01T10:00:00+00:00"


def _store(tmp_path):  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def test_render_hypotheses_empty(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    text = render_hypotheses(store)
    assert "# Hypotheses" in text
    assert "No hypotheses yet" in text
    store.close()


def test_render_hypotheses_rows(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    upsert_hypothesis(
        store,
        hypothesis_id="abc123",
        name="Structural-floor merger arb",
        thesis="spread too wide",
        edge_source="structural_floor",
        catalyst_gated=True,
        origin="llm",
        generation=2,
        parent_id=None,
        structure_features=["floor_gated", "catalyst:merger_close"],
        route="catalyst_discovery",
        created_at=NOW,
    )
    text = render_hypotheses(store)
    assert "abc123" in text
    assert "Structural-floor merger arb" in text
    assert "llm" in text
    assert "floor_gated" in text
    assert "catalyst_discovery" in text
    store.close()


def test_render_structure_edge_empty(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    text = render_structure_edge(store)
    assert "# Structure edge" in text
    assert "No structure edge learned yet" in text
    store.close()


def test_render_structure_edge_rows(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    upsert_structure_edge(
        store,
        feature="floor_gated",
        n_resolved=8,
        n_favorable=6,
        prior_mean=0.5,
        posterior_p=0.611,
        updated_at=NOW,
    )
    text = render_structure_edge(store)
    assert "floor_gated" in text
    assert "| 8 |" in text
    assert "| 6 |" in text
    assert "75%" in text  # 6/8
    assert "0.611" in text
    store.close()


def test_render_confirmed_empty_and_rows(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    assert "Nothing tested yet" in render_confirmed(store)
    replace_structure_confirmations(store, [("floor_gated", 12, 11, 0.003, True, 0.05, 2, NOW)])
    text = render_confirmed(store)
    assert "floor_gated" in text
    assert "CONFIRMED" in text
    assert "0.003" in text  # p-value
    store.close()


def test_render_shelf_empty_and_populated(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    text = render_shelf(store)
    assert "# The shelf" in text
    assert "No verified edge yet" in text
    assert "None. Promote" in text  # promotions section empty

    # A confirmed feature with a learned posterior surfaces as a ranked shelf entry.
    replace_structure_confirmations(store, [("floor_gated", 12, 11, 0.003, True, 0.05, 1, NOW)])
    upsert_structure_edge(
        store,
        feature="floor_gated",
        n_resolved=12,
        n_favorable=11,
        prior_mean=0.5,
        posterior_p=0.74,
        updated_at=NOW,
    )
    upsert_hypothesis(
        store,
        hypothesis_id="h1",
        name="h",
        thesis="t",
        edge_source="structural_floor",
        catalyst_gated=True,
        origin="llm",
        generation=0,
        parent_id=None,
        structure_features=["floor_gated"],
        route="catalyst_discovery",
        created_at=NOW,
    )
    record_promotion(store, hypothesis_id="h1", tier="live_money", armed_by="joe", armed_at=NOW)
    text = render_shelf(store)
    assert "floor_gated" in text
    assert "0.740" in text  # posterior edge
    assert "live_money" in text  # promotion listed
    store.close()


def test_render_decay_empty_and_rows(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    assert "Nothing flagged" in render_decay(store)
    replace_decay_flags(store, [("insider_confirmed", "negative_edge", 0.2, 10, NOW)])
    text = render_decay(store)
    assert "insider_confirmed" in text
    assert "negative_edge" in text
    assert "20%" in text
    store.close()
