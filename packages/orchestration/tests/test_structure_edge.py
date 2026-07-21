"""Level-3 structure meta-learner: per-feature Bayesian shrinkage + min-sample gate."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from finforge_orchestration import recalibration
from finforge_orchestration.recalibration import (
    MIN_SAMPLE,
    PSEUDO_STRENGTH,
    StructureEdgeReport,
    recalibrate_structure_edge,
)
from finforge_store.db import EvidenceStore
from finforge_store.queries.hypotheses import all_structure_edges, feature_edge_weights
from finforge_store.writers.hypotheses import set_outcome_hypothesis, upsert_hypothesis
from finforge_store.writers.orders import write_order
from finforge_store.writers.outcomes import record_prediction, set_catalyst_resolution

NOW = datetime(2026, 7, 1, 10, 0, tzinfo=UTC)


def _store(tmp_path) -> EvidenceStore:  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def _hypothesis(store: EvidenceStore, hid: str, features: list[str]) -> None:
    upsert_hypothesis(
        store,
        hypothesis_id=hid,
        name=f"hyp {hid}",
        thesis="because",
        edge_source="structural_floor",
        catalyst_gated=True,
        origin="llm",
        generation=0,
        parent_id=None,
        structure_features=features,
        route="catalyst_discovery",
        created_at=NOW.isoformat(),
    )


def _graded(store: EvidenceStore, order_id: str, hid: str, resolution: str) -> None:
    write_order(
        store,
        order_id=order_id,
        client_order_id=f"c-{order_id}",
        broker_order_id=f"b-{order_id}",
        ticker=order_id.upper()[:6],
        side="buy",
        notional_usd=1000,
        status="accepted",
        submitted_at="2026-06-01T10:00:00+00:00",
    )
    record_prediction(
        store,
        order_id=order_id,
        ticker=order_id.upper()[:6],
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
    set_outcome_hypothesis(store, order_id=order_id, hypothesis_id=hid)
    set_catalyst_resolution(
        store, order_id=order_id, resolution=resolution, reconciled_at="2026-06-30T10:00:00+00:00"
    )


def _seed_feature(
    store: EvidenceStore, hid: str, features: list[str], *, favorable: int, unfavorable: int
) -> None:
    _hypothesis(store, hid, features)
    idx = 0
    for _ in range(favorable):
        _graded(store, f"{hid}-f{idx}", hid, "favorable")
        idx += 1
    for _ in range(unfavorable):
        _graded(store, f"{hid}-u{idx}", hid, "unfavorable")
        idx += 1


def test_structure_posterior_shrinks_toward_neutral_half(tmp_path) -> None:  # type: ignore[no-untyped-def]
    # floor_gated: 6 favorable / 2 unfavorable => n=8, k=6, anchor 0.5.
    store = _store(tmp_path)
    _seed_feature(store, "h1", ["floor_gated"], favorable=6, unfavorable=2)
    report = recalibrate_structure_edge(store, now=NOW)

    expected = (0.5 * PSEUDO_STRENGTH + 6) / (PSEUDO_STRENGTH + 8)
    assert feature_edge_weights(store)["floor_gated"] == pytest.approx(expected)
    assert isinstance(report, StructureEdgeReport)
    pub = {p.feature: p for p in report.published}
    assert pub["floor_gated"].n_resolved == 8
    assert pub["floor_gated"].posterior_p == pytest.approx(expected)
    store.close()


def test_shared_feature_pools_across_hypotheses(tmp_path) -> None:  # type: ignore[no-untyped-def]
    # Two distinct structures both carry 'floor_gated'; evidence pools (that is the
    # whole point of structure-level learning vs per-strategy).
    store = _store(tmp_path)
    _seed_feature(store, "h1", ["floor_gated", "insider_confirmed"], favorable=3, unfavorable=1)
    _seed_feature(store, "h2", ["floor_gated"], favorable=2, unfavorable=0)
    recalibrate_structure_edge(store, now=NOW)
    # floor_gated pooled: n=6, k=5.
    expected = (0.5 * PSEUDO_STRENGTH + 5) / (PSEUDO_STRENGTH + 6)
    assert feature_edge_weights(store)["floor_gated"] == pytest.approx(expected)
    # insider_confirmed only on h1: n=4 (< MIN_SAMPLE) => withheld.
    assert "insider_confirmed" not in feature_edge_weights(store)
    store.close()


def test_below_min_sample_feature_withheld(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_feature(store, "h1", ["floor_gated"], favorable=2, unfavorable=1)  # n=3
    report = recalibrate_structure_edge(store, now=NOW)
    assert all_structure_edges(store) == []
    assert "floor_gated" in report.skipped_below_sample
    assert report.published == []
    assert MIN_SAMPLE == 5
    store.close()


def test_empty_store_publishes_nothing(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    report = recalibrate_structure_edge(store, now=NOW)
    assert report.published == []
    assert report.skipped_below_sample == []
    assert report.errors == []
    store.close()


def test_fail_soft_one_bad_feature_never_aborts(  # type: ignore[no-untyped-def]
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _store(tmp_path)
    _seed_feature(store, "h1", ["floor_gated"], favorable=5, unfavorable=1)  # n=6
    _seed_feature(store, "h2", ["evidence_gated"], favorable=5, unfavorable=1)  # n=6

    real_upsert = recalibration.upsert_structure_edge

    def _flaky(store, **kwargs):  # type: ignore[no-untyped-def]
        if kwargs["feature"] == "floor_gated":
            raise RuntimeError("boom")
        return real_upsert(store, **kwargs)

    monkeypatch.setattr(recalibration, "upsert_structure_edge", _flaky)
    report = recalibrate_structure_edge(store, now=NOW)

    assert [e.split(":")[0] for e in report.errors] == ["floor_gated"]
    weights = feature_edge_weights(store)
    assert "floor_gated" not in weights  # the bad one wrote nothing
    assert "evidence_gated" in weights  # the good one still landed
    store.close()
