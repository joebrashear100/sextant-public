"""Phase 7: the live-money broker must be unreachable unless every gate holds."""

from __future__ import annotations

import pytest
from finforge_orchestration.brokers.live import (
    LiveAlpacaBroker,
    LiveMoneyDisabledError,
    build_live_broker,
    live_money_blockers,
)
from finforge_store.db import EvidenceStore
from finforge_store.writers.orders import set_autotrade_state
from finforge_store.writers.promotions import record_promotion

NOW = "2026-07-03T12:00:00+00:00"
HID = "hyp-live"


def _store(tmp_path) -> EvidenceStore:  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def _persist_hyp(store: EvidenceStore) -> None:
    # A promotion row references hypotheses(hypothesis_id); create the parent first.
    from finforge_store.writers.hypotheses import upsert_hypothesis  # noqa: PLC0415

    upsert_hypothesis(
        store,
        hypothesis_id=HID,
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


def test_direct_construction_is_forbidden() -> None:
    # Without the private grant, the class refuses to construct at all.
    with pytest.raises(LiveMoneyDisabledError, match="cannot be constructed directly"):
        LiveAlpacaBroker(_authorization=object(), hypothesis_id=HID)  # type: ignore[arg-type]


def test_blocked_by_default_no_env_no_promotion(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.delenv("FINFORGE_LIVE_MONEY", raising=False)
    store = _store(tmp_path)
    blockers = live_money_blockers(store, hypothesis_id=HID)
    assert set(blockers) == {"live_money_env", "not_promoted", "kill_switch"}
    with pytest.raises(LiveMoneyDisabledError, match="unmet gates"):
        build_live_broker(store, hypothesis_id=HID)
    store.close()


def test_blocked_when_env_set_but_not_promoted(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("FINFORGE_LIVE_MONEY", "1")
    store = _store(tmp_path)
    set_autotrade_state(store, enabled=True)
    assert live_money_blockers(store, hypothesis_id=HID) == ["not_promoted"]
    with pytest.raises(LiveMoneyDisabledError):
        build_live_broker(store, hypothesis_id=HID)
    store.close()


def test_blocked_when_promoted_but_kill_switch_off(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("FINFORGE_LIVE_MONEY", "1")
    store = _store(tmp_path)
    _persist_hyp(store)
    record_promotion(store, hypothesis_id=HID, tier="live_money", armed_by="j", armed_at=NOW)
    # kill switch NOT armed
    assert live_money_blockers(store, hypothesis_id=HID) == ["kill_switch"]
    store.close()


def test_allowed_only_when_all_gates_hold(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("FINFORGE_LIVE_MONEY", "1")
    store = _store(tmp_path)
    _persist_hyp(store)
    record_promotion(store, hypothesis_id=HID, tier="live_money", armed_by="j", armed_at=NOW)
    set_autotrade_state(store, enabled=True)
    assert live_money_blockers(store, hypothesis_id=HID) == []
    broker = build_live_broker(store, hypothesis_id=HID)  # constructs, but places nothing
    assert isinstance(broker, LiveAlpacaBroker)
    assert broker.dry_run is False
    store.close()
