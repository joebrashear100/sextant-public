"""Promotion ledger store layer: migration, writer, queries."""

from __future__ import annotations

from finforge_store.db import EvidenceStore
from finforge_store.queries.promotions import (
    all_promotions,
    get_promotion,
    is_live_promoted,
)
from finforge_store.writers.hypotheses import upsert_hypothesis
from finforge_store.writers.promotions import record_promotion

NOW = "2026-07-03T12:00:00+00:00"


def _store(tmp_path) -> EvidenceStore:  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def _hyp(store: EvidenceStore, hid: str) -> None:
    upsert_hypothesis(
        store,
        hypothesis_id=hid,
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


def test_migration_0008_creates_promotions(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    tables = {
        r["name"] for r in store.conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    assert "promotions" in tables
    store.close()


def test_record_and_read_promotion(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _hyp(store, "h1")
    assert not is_live_promoted(store, "h1")
    record_promotion(store, hypothesis_id="h1", tier="live_money", armed_by="joe", armed_at=NOW)
    assert is_live_promoted(store, "h1")
    row = get_promotion(store, "h1")
    assert row is not None and row["tier"] == "live_money" and row["armed_by"] == "joe"
    assert len(all_promotions(store)) == 1
    store.close()


def test_paper_scaled_is_not_live(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _hyp(store, "h1")
    record_promotion(store, hypothesis_id="h1", tier="paper_scaled", armed_by="j", armed_at=NOW)
    assert not is_live_promoted(store, "h1")  # only live_money counts as a live gate
    store.close()
