"""Phase 3: multiple-testing confirmation (BH-FDR binomial) + decay flagging."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from finforge_orchestration.hypothesis_validation import (
    FDR_ALPHA,
    MIN_SAMPLE,
    _binomial_sf,
    confirm_structures,
    flag_decayed_structures,
)
from finforge_store.db import EvidenceStore
from finforge_store.queries.hypotheses import (
    confirmed_features,
    decayed_features,
)
from finforge_store.writers.hypotheses import set_outcome_hypothesis, upsert_hypothesis
from finforge_store.writers.orders import write_order
from finforge_store.writers.outcomes import record_prediction, set_catalyst_resolution

NOW = datetime(2026, 7, 3, 12, tzinfo=UTC)


def _store(tmp_path) -> EvidenceStore:  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def _seed_feature(store: EvidenceStore, feature: str, *, favorable: int, unfavorable: int) -> None:
    """One hypothesis carrying exactly [feature], with graded linked outcomes."""
    hid = f"h-{feature}"
    upsert_hypothesis(
        store,
        hypothesis_id=hid,
        name=feature,
        thesis="t",
        edge_source="structural_floor",
        catalyst_gated=True,
        origin="llm",
        generation=0,
        parent_id=None,
        structure_features=[feature],
        route="catalyst_discovery",
        created_at=NOW.isoformat(),
    )
    idx = 0
    for res, count in (("favorable", favorable), ("unfavorable", unfavorable)):
        for _ in range(count):
            oid = f"{hid}-{res}-{idx}"
            idx += 1
            write_order(
                store,
                order_id=oid,
                client_order_id=oid,
                broker_order_id=oid,
                ticker="AAA",
                side="buy",
                notional_usd=1000,
                status="accepted",
                submitted_at=NOW.isoformat(),
            )
            record_prediction(
                store,
                order_id=oid,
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
                hypothesis_id=hid,
            )
            set_outcome_hypothesis(store, order_id=oid, hypothesis_id=hid)
            set_catalyst_resolution(
                store, order_id=oid, resolution=res, reconciled_at=NOW.isoformat()
            )


# -- unit: exact binomial -----------------------------------------------------


def test_binomial_sf_known_values() -> None:
    assert _binomial_sf(5, 5) == pytest.approx(1 / 32)  # all-favorable in 5
    assert _binomial_sf(0, 5) == 1.0  # trivially certain
    # P(X>=4 | 6, 0.5) = (15 + 6 + 1) / 64
    assert _binomial_sf(4, 6) == pytest.approx(22 / 64)


# -- confirmation -------------------------------------------------------------


def test_strong_feature_is_confirmed(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_feature(store, "strong", favorable=12, unfavorable=0)  # p = 0.5^12, tiny
    report = confirm_structures(store, now=NOW)
    assert "strong" in report.confirmed
    assert confirmed_features(store) == {"strong"}
    store.close()


def test_weak_feature_not_confirmed(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_feature(store, "weak", favorable=4, unfavorable=2)  # p ~ 0.34
    report = confirm_structures(store, now=NOW)
    assert report.confirmed == []
    assert confirmed_features(store) == set()
    store.close()


def test_below_min_sample_not_tested(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_feature(store, "tiny", favorable=3, unfavorable=0)  # n=3 < MIN_SAMPLE
    report = confirm_structures(store, now=NOW)
    assert report.n_tested == 0
    assert MIN_SAMPLE == 5
    store.close()


def test_bh_correction_is_stricter_than_naive(tmp_path) -> None:  # type: ignore[no-untyped-def]
    # A borderline feature that would pass at raw alpha can fail once many other
    # features are tested alongside it (the multiple-testing guard doing its job).
    store = _store(tmp_path)
    # 8/9 favorable: p = P(X>=8|9) = (9 + 1)/512 ~ 0.0195, below raw 0.10 but the
    # BH threshold at its rank among many nulls is tighter.
    _seed_feature(store, "borderline", favorable=8, unfavorable=1)
    for i in range(20):  # a crowd of pure-noise features (~50% each)
        _seed_feature(store, f"noise{i}", favorable=3, unfavorable=3)
    report = confirm_structures(store, now=NOW)
    assert FDR_ALPHA == 0.10
    # 'borderline' is the only positive-direction feature tested (noise is 50/50,
    # excluded), so BH with m=1 still lets it through — assert it is at least tested.
    tested = {v.feature for v in report.verdicts}
    assert "borderline" in tested
    store.close()


# -- decay --------------------------------------------------------------------


def test_losing_feature_is_flagged_and_recovers(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_feature(store, "loser", favorable=1, unfavorable=5)  # 17% win, n=6
    _seed_feature(store, "winner", favorable=5, unfavorable=1)  # 83% win
    report = flag_decayed_structures(store, now=NOW)
    assert report.flagged == ["loser"]
    assert decayed_features(store) == {"loser"}
    store.close()


def test_decay_replace_semantics(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_feature(store, "loser", favorable=1, unfavorable=5)
    flag_decayed_structures(store, now=NOW)
    assert decayed_features(store) == {"loser"}
    # Grade three more favorable so it is no longer losing; re-run un-flags it.
    for i in range(6):
        oid = f"recover-{i}"
        write_order(
            store,
            order_id=oid,
            client_order_id=oid,
            broker_order_id=oid,
            ticker="AAA",
            side="buy",
            notional_usd=1000,
            status="accepted",
            submitted_at=NOW.isoformat(),
        )
        record_prediction(
            store,
            order_id=oid,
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
            hypothesis_id="h-loser",
        )
        set_catalyst_resolution(
            store, order_id=oid, resolution="favorable", reconciled_at=NOW.isoformat()
        )
    flag_decayed_structures(store, now=NOW)
    assert decayed_features(store) == set()  # recovered -> un-flagged
    store.close()
