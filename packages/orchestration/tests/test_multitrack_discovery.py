"""Multi-track discovery + autotrade: track filtering and per-track derivation (T7)."""

from __future__ import annotations

from datetime import UTC, datetime

from finforge_core.enums import CatalystType, Track
from finforge_orchestration.discovery_v2 import (
    derive_inputs_for_ticker,
    discover_binary_trades_v2,
)
from finforge_orchestration.seeds import seed_demo_universe, seed_track_example
from finforge_store.db import EvidenceStore

TODAY = datetime(2026, 6, 30, 12, tzinfo=UTC)


def _store(tmp_path):  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def test_merger_example_derives_under_merger_prior(tmp_path) -> None:
    store = _store(tmp_path)
    seed_track_example(store, Track.M_AND_A, today=TODAY)
    # The all-cash definitive merger posture -> 0.93 starting prior (not biotech 0.50).
    inputs = derive_inputs_for_ticker(store, "DEAL", today=TODAY)
    assert inputs.p_favorable == 0.93
    store.close()


def test_tracks_filter_restricts_universe(tmp_path) -> None:
    store = _store(tmp_path)
    seed_demo_universe(store, today=TODAY)  # one catalyst per non-biotech track
    # Filtering to M&A yields only the merger candidate.
    report = discover_binary_trades_v2(
        store, today=TODAY, tracks={Track.M_AND_A}, exclude_existing=False
    )
    assert [c.ticker for c in report.candidates] == ["DEAL"]
    assert report.candidates[0].catalyst.catalyst_type == CatalystType.MERGER_CLOSE
    store.close()


def test_unfiltered_screens_all_tracks(tmp_path) -> None:
    store = _store(tmp_path)
    seeded = seed_demo_universe(store, today=TODAY)
    report = discover_binary_trades_v2(store, today=TODAY, exclude_existing=False)
    assert {c.ticker for c in report.candidates} == set(seeded)
    store.close()


def test_regulatory_example_derives_under_regulatory_prior(tmp_path) -> None:
    store = _store(tmp_path)
    seed_track_example(store, Track.REGULATORY_NONFDA, today=TODAY)
    inputs = derive_inputs_for_ticker(store, "RGLA", today=TODAY)
    # CHMP positive-opinion posture -> 0.90 prior.
    assert inputs.p_favorable == 0.90
    store.close()
