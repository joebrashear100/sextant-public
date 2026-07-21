"""Phase 7: the quadruple-gated real-money promotion (gates must BLOCK by default)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from finforge_orchestration.promotion import (
    REQUIRED_CONFIRM_PHRASE,
    PromotionBlockedError,
    failed_gates,
    promote_to_live,
)
from finforge_store.db import EvidenceStore
from finforge_store.queries.promotions import is_live_promoted
from finforge_store.writers.hypotheses import (
    replace_structure_confirmations,
    upsert_hypothesis,
)
from finforge_store.writers.orders import set_autotrade_state

NOW = datetime(2026, 7, 3, 12, tzinfo=UTC)
HID = "hyp-live"


def _store(tmp_path) -> EvidenceStore:  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def _persist_hypothesis(store: EvidenceStore) -> None:
    upsert_hypothesis(
        store,
        hypothesis_id=HID,
        name="floored merger arb",
        thesis="t",
        edge_source="structural_floor",
        catalyst_gated=True,
        origin="llm",
        generation=0,
        parent_id=None,
        structure_features=["floor_gated", "catalyst:merger_close"],
        route="catalyst_discovery",
        created_at=NOW.isoformat(),
    )


def _confirm_floor(store: EvidenceStore) -> None:
    replace_structure_confirmations(
        store, [("floor_gated", 12, 11, 0.003, True, 0.05, 1, NOW.isoformat())]
    )


def _all_gates_open(store: EvidenceStore) -> None:
    """Set up the store so every gate passes (the only state that permits promotion)."""
    _persist_hypothesis(store)
    _confirm_floor(store)
    set_autotrade_state(store, enabled=True, mc_gate_passed=True)


def test_all_gates_pass_records_promotion(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _all_gates_open(store)
    result = promote_to_live(
        store,
        hypothesis_id=HID,
        confirm_phrase=REQUIRED_CONFIRM_PHRASE,
        armed_by="joe",
        now=NOW,
    )
    assert result.tier == "live_money"
    assert is_live_promoted(store, HID)
    store.close()


def test_wrong_phrase_blocks(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _all_gates_open(store)
    assert "confirm_phrase" in failed_gates(store, hypothesis_id=HID, confirm_phrase="nope")
    with pytest.raises(PromotionBlockedError, match="confirm_phrase"):
        promote_to_live(store, hypothesis_id=HID, confirm_phrase="nope", armed_by="j", now=NOW)
    assert not is_live_promoted(store, HID)  # nothing recorded
    store.close()


def test_unconfirmed_structure_blocks(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _persist_hypothesis(store)  # no confirmation
    set_autotrade_state(store, enabled=True, mc_gate_passed=True)
    assert "fdr_confirmed" in failed_gates(
        store, hypothesis_id=HID, confirm_phrase=REQUIRED_CONFIRM_PHRASE
    )
    store.close()


def test_mc_gate_off_blocks(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _persist_hypothesis(store)
    _confirm_floor(store)
    set_autotrade_state(store, enabled=True)  # mc gate not passed
    assert "mc_gate" in failed_gates(
        store, hypothesis_id=HID, confirm_phrase=REQUIRED_CONFIRM_PHRASE
    )
    store.close()


def test_kill_switch_off_blocks(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _persist_hypothesis(store)
    _confirm_floor(store)
    set_autotrade_state(store, mc_gate_passed=True)  # not enabled
    assert "kill_switch" in failed_gates(
        store, hypothesis_id=HID, confirm_phrase=REQUIRED_CONFIRM_PHRASE
    )
    store.close()


def test_unknown_hypothesis_blocks(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    set_autotrade_state(store, enabled=True, mc_gate_passed=True)
    assert failed_gates(store, hypothesis_id="ghost", confirm_phrase=REQUIRED_CONFIRM_PHRASE) == [
        "unknown_hypothesis"
    ]
    store.close()


def test_default_state_blocks_everything(tmp_path) -> None:  # type: ignore[no-untyped-def]
    # A fresh store with a hypothesis but nothing else: every gate but existence fails.
    store = _store(tmp_path)
    _persist_hypothesis(store)
    failed = failed_gates(store, hypothesis_id=HID, confirm_phrase="")
    assert set(failed) == {"fdr_confirmed", "mc_gate", "kill_switch", "confirm_phrase"}
    store.close()
