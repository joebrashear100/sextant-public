"""Phase 1: reconstructing the active compiled hypothesis population from the store."""

from __future__ import annotations

from finforge_core.enums import CatalystType
from finforge_orchestration.hypothesis_runtime import (
    _compiled_from_row,
    _compiled_options_positioning_from_row,
    active_catalyst_hypotheses,
    active_options_positioning_hypotheses,
)
from finforge_store.db import EvidenceStore
from finforge_store.writers.hypotheses import upsert_hypothesis

NOW = "2026-07-03T10:00:00+00:00"


def _store(tmp_path) -> EvidenceStore:  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def _persist(
    store: EvidenceStore, hid: str, features: list[str], *, route: str = "catalyst_discovery"
) -> None:
    upsert_hypothesis(
        store,
        hypothesis_id=hid,
        name=f"hyp {hid}",
        thesis="t",
        edge_source="structural_floor",
        catalyst_gated=route == "catalyst_discovery",
        origin="llm",
        generation=0,
        parent_id=None,
        structure_features=features,
        route=route,
        created_at=NOW,
    )


def test_compiled_from_row_reconstructs_types_and_gates() -> None:
    row = {
        "hypothesis_id": "h1",
        "route": "catalyst_discovery",
        "structure_features": '["catalyst:merger_close", "catalyst:tender_offer", '
        '"floor_gated", "insider_confirmed", "catalyst_gated", "edge:structural_floor"]',
    }
    compiled = _compiled_from_row(row)
    assert compiled is not None
    assert set(compiled.catalyst_types) == {CatalystType.MERGER_CLOSE, CatalystType.TENDER_OFFER}
    assert compiled.require_structural_floor is True
    assert compiled.require_insider_cluster is True
    assert compiled.require_primary_evidence is False
    assert compiled.route == "catalyst_discovery"


def test_compiled_from_row_skips_mechanical_route() -> None:
    row = {
        "hypothesis_id": "h2",
        "route": "mechanical_lab",
        "structure_features": '["mechanical", "edge:technical_reversion"]',
    }
    assert _compiled_from_row(row) is None


def test_compiled_from_row_skips_when_no_catalyst_tags() -> None:
    row = {
        "hypothesis_id": "h3",
        "route": "catalyst_discovery",
        "structure_features": '["catalyst_gated", "floor_gated"]',  # no catalyst:<type>
    }
    assert _compiled_from_row(row) is None


def test_compiled_from_row_fail_soft_on_bad_json() -> None:
    row = {"hypothesis_id": "h4", "route": "catalyst_discovery", "structure_features": "not json{"}
    assert _compiled_from_row(row) is None


def test_compiled_from_row_skips_unknown_catalyst_tag() -> None:
    # An unknown catalyst tag is dropped; a valid one still reconstructs.
    row = {
        "hypothesis_id": "h5",
        "route": "catalyst_discovery",
        "structure_features": '["catalyst:not_a_real_type", "catalyst:pdufa"]',
    }
    compiled = _compiled_from_row(row)
    assert compiled is not None
    assert set(compiled.catalyst_types) == {CatalystType.PDUFA}


def test_active_catalyst_hypotheses_filters_and_loads(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _persist(store, "cat1", ["catalyst:pdufa", "catalyst_gated", "edge:catalyst_base_rate"])
    _persist(store, "cat2", ["catalyst:merger_close", "catalyst_gated", "floor_gated"])
    _persist(store, "mech", ["mechanical", "edge:technical_reversion"], route="mechanical_lab")

    active = active_catalyst_hypotheses(store)
    ids = {c.hypothesis_id for c in active}
    assert ids == {"cat1", "cat2"}  # mechanical excluded
    store.close()


def test_compiled_options_positioning_from_row_reconstructs_gates() -> None:
    row = {
        "hypothesis_id": "op1",
        "route": "options_positioning",
        "structure_features": '["iv_rank_gated", "unusual_volume_gated", "mechanical", '
        '"edge:options_positioning"]',
    }
    compiled = _compiled_options_positioning_from_row(row)
    assert compiled is not None
    assert compiled.route == "options_positioning"
    assert compiled.require_iv_rank_extreme is True
    assert compiled.require_unusual_options_volume is True


def test_compiled_options_positioning_from_row_skips_other_routes() -> None:
    row = {
        "hypothesis_id": "cat1",
        "route": "catalyst_discovery",
        "structure_features": '["catalyst:pdufa", "catalyst_gated"]',
    }
    assert _compiled_options_positioning_from_row(row) is None


def test_compiled_options_positioning_from_row_fail_soft_on_bad_json() -> None:
    row = {
        "hypothesis_id": "op2",
        "route": "options_positioning",
        "structure_features": "not json{",
    }
    assert _compiled_options_positioning_from_row(row) is None


def test_active_options_positioning_hypotheses_filters_and_loads(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _persist(store, "cat1", ["catalyst:pdufa", "catalyst_gated"])
    _persist(
        store,
        "op1",
        ["iv_rank_gated", "mechanical", "edge:options_positioning"],
        route="options_positioning",
    )
    _persist(store, "mech", ["mechanical", "edge:technical_reversion"], route="mechanical_lab")

    active = active_options_positioning_hypotheses(store)
    ids = {c.hypothesis_id for c in active}
    assert ids == {"op1"}
    store.close()
