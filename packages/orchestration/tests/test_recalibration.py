"""The Bayesian prior self-tuner: shrinkage math + the min-sample gate."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from finforge_orchestration import recalibration
from finforge_orchestration.recalibration import (
    MIN_SAMPLE,
    PSEUDO_STRENGTH,
    RecalibrationReport,
    recalibrate_priors,
)
from finforge_store.db import EvidenceStore
from finforge_store.queries.learned_priors import all_learned_priors, learned_prior_for
from finforge_store.writers.orders import write_order
from finforge_store.writers.outcomes import record_prediction, set_catalyst_resolution

NOW = datetime(2026, 7, 1, 10, 0, tzinfo=UTC)


def _store(tmp_path) -> EvidenceStore:  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def _grade(store: EvidenceStore, order_id: str, catalyst_type: str, resolution: str) -> None:
    write_order(
        store,
        order_id=order_id,
        client_order_id=f"c-{order_id}",
        broker_order_id=f"b-{order_id}",
        ticker=order_id.upper(),
        side="buy",
        notional_usd=1000,
        status="accepted",
        submitted_at="2026-06-01T10:00:00+00:00",
    )
    record_prediction(
        store,
        order_id=order_id,
        ticker=order_id.upper(),
        asym_run_id=None,
        predicted_p=0.85,
        upside_to_target_pct=0.8,
        downside_to_floor_pct=0.5,
        predicted_ev_pct=60.5,
        total_points=8,
        catalyst_type=catalyst_type,
        catalyst_expected_date="2026-09-01",
        criteria=[(1, "p_favorable", 3, 3)],
    )
    set_catalyst_resolution(
        store, order_id=order_id, resolution=resolution, reconciled_at="2026-06-30T10:00:00+00:00"
    )


def _seed_n(
    store: EvidenceStore, catalyst_type: str, *, favorable: int, unfavorable: int
) -> None:
    idx = 0
    for _ in range(favorable):
        _grade(store, f"{catalyst_type}-fav-{idx}", catalyst_type, "favorable")
        idx += 1
    for _ in range(unfavorable):
        _grade(store, f"{catalyst_type}-unf-{idx}", catalyst_type, "unfavorable")
        idx += 1


def test_posterior_matches_bayesian_shrinkage(tmp_path) -> None:  # type: ignore[no-untyped-def]
    # MERGER: 9 favorable / 3 unfavorable => n=12, k=9, anchor prior_mean=0.85.
    store = _store(tmp_path)
    _seed_n(store, "merger_close", favorable=9, unfavorable=3)
    report = recalibrate_priors(store, now=NOW)

    expected = (0.85 * PSEUDO_STRENGTH + 9) / (PSEUDO_STRENGTH + 12)
    assert learned_prior_for(store, "merger_close") == pytest.approx(expected)

    assert isinstance(report, RecalibrationReport)
    assert len(report.published) == 1
    pub = report.published[0]
    assert pub.catalyst_type == "merger_close"
    assert pub.n_resolved == 12
    assert pub.n_favorable == 9
    assert pub.posterior_p == pytest.approx(expected)
    assert report.run_at == NOW.isoformat()
    store.close()


def test_below_min_sample_is_skipped_no_row(tmp_path) -> None:  # type: ignore[no-untyped-def]
    # n=3 (< MIN_SAMPLE) => the min-sample guard holds the prior back entirely.
    assert MIN_SAMPLE == 5
    store = _store(tmp_path)
    _seed_n(store, "pdufa", favorable=2, unfavorable=1)
    report = recalibrate_priors(store, now=NOW)

    assert learned_prior_for(store, "pdufa") is None  # no row published
    assert all_learned_priors(store) == []
    assert [s.catalyst_type for s in report.skipped_below_sample] == ["pdufa"]
    assert report.skipped_below_sample[0].n_resolved == 3
    assert report.published == []
    store.close()


def test_exactly_min_sample_publishes(tmp_path) -> None:  # type: ignore[no-untyped-def]
    # Boundary: n == MIN_SAMPLE crosses the gate and publishes.
    store = _store(tmp_path)
    _seed_n(store, "spinoff", favorable=4, unfavorable=1)  # n=5
    recalibrate_priors(store, now=NOW)
    expected = (0.70 * PSEUDO_STRENGTH + 4) / (PSEUDO_STRENGTH + 5)
    assert learned_prior_for(store, "spinoff") == pytest.approx(expected)
    store.close()


def test_unanchored_type_shrinks_toward_half(tmp_path) -> None:  # type: ignore[no-untyped-def]
    # A catalyst type with no _PRIOR_MEAN entry uses the neutral 0.5 default.
    store = _store(tmp_path)
    _seed_n(store, "court_ruling", favorable=5, unfavorable=1)  # n=6, not in _PRIOR_MEAN
    recalibrate_priors(store, now=NOW)
    expected = (0.5 * PSEUDO_STRENGTH + 5) / (PSEUDO_STRENGTH + 6)
    assert learned_prior_for(store, "court_ruling") == pytest.approx(expected)
    store.close()


def test_recalibration_is_idempotent(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_n(store, "merger_close", favorable=9, unfavorable=3)
    recalibrate_priors(store, now=NOW)
    first = learned_prior_for(store, "merger_close")
    # Running again over the same outcomes yields the same value, one row.
    recalibrate_priors(store, now=datetime(2026, 7, 2, 10, 0, tzinfo=UTC))
    assert learned_prior_for(store, "merger_close") == first
    assert len(all_learned_priors(store)) == 1
    store.close()


def test_empty_store_publishes_nothing(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    report = recalibrate_priors(store, now=NOW)
    assert report.published == []
    assert report.skipped_below_sample == []
    assert report.errors == []
    store.close()


def test_fail_soft_one_bad_type_never_aborts_the_run(  # type: ignore[no-untyped-def]
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A malformed upsert on one catalyst type must be caught and recorded, while
    # every other type still publishes (the design's per-type try/except).
    store = _store(tmp_path)
    _seed_n(store, "merger_close", favorable=9, unfavorable=3)  # n=12
    _seed_n(store, "spinoff", favorable=4, unfavorable=1)  # n=5

    real_upsert = recalibration.upsert_learned_prior

    def _flaky_upsert(store, **kwargs):  # type: ignore[no-untyped-def]
        if kwargs["catalyst_type"] == "merger_close":
            raise RuntimeError("boom")
        return real_upsert(store, **kwargs)

    monkeypatch.setattr(recalibration, "upsert_learned_prior", _flaky_upsert)
    report = recalibrate_priors(store, now=NOW)

    assert [e.split(":")[0] for e in report.errors] == ["merger_close"]
    assert learned_prior_for(store, "merger_close") is None  # the bad one wrote nothing
    assert learned_prior_for(store, "spinoff") is not None  # the good one still landed
    assert [p.catalyst_type for p in report.published] == ["spinoff"]
    store.close()
