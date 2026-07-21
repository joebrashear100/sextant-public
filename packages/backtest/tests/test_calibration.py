"""Calibration math against hand-computed values on seeded graded outcomes."""

from __future__ import annotations

import pytest
from finforge_backtest.calibration import calibration_report
from finforge_store.db import EvidenceStore
from finforge_store.writers.orders import write_order
from finforge_store.writers.outcomes import (
    record_prediction,
    set_catalyst_resolution,
    update_exit,
    update_fill,
)

NOW = "2026-07-01T10:00:00+00:00"


def _store(tmp_path) -> EvidenceStore:  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def _closed_trade(
    store: EvidenceStore,
    order_id: str,
    ticker: str,
    *,
    predicted_p: float,
    predicted_ev_pct: float | None,
    realized_pnl_pct: float,
    resolution: str,
    criteria: list[tuple[int, str, int, int]],
) -> None:
    write_order(
        store,
        order_id=order_id,
        client_order_id=f"c-{order_id}",
        broker_order_id=f"b-{order_id}",
        ticker=ticker,
        side="buy",
        notional_usd=1000,
        status="accepted",
        submitted_at=NOW,
    )
    record_prediction(
        store,
        order_id=order_id,
        ticker=ticker,
        asym_run_id=None,
        predicted_p=predicted_p,
        upside_to_target_pct=1.0,
        downside_to_floor_pct=0.5,
        predicted_ev_pct=predicted_ev_pct,
        total_points=8,
        catalyst_type="pdufa",
        catalyst_expected_date="2026-08-01",
        criteria=criteria,
    )
    update_fill(
        store, order_id=order_id, fill_price="10", fill_qty="100", filled_at=NOW, reconciled_at=NOW
    )
    update_exit(
        store,
        order_id=order_id,
        exit_price="11",
        exit_qty="100",
        exit_at="2026-08-02T14:00:00+00:00",
        realized_pnl_usd="100",
        realized_pnl_pct=realized_pnl_pct,
        reconciled_at=NOW,
    )
    set_catalyst_resolution(store, order_id=order_id, resolution=resolution, reconciled_at=NOW)


def test_min_sample_guard_withholds_report(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _closed_trade(
        store,
        "o1",
        "AAAA",
        predicted_p=0.9,
        predicted_ev_pct=5.0,
        realized_pnl_pct=10.0,
        resolution="favorable",
        criteria=[(1, "p", 3, 3)],
    )
    r = calibration_report(store, min_sample=3)
    assert r.sample_size == 1 and r.resolved_size == 1
    assert r.overall_brier_score is None
    assert "min_sample" in r.notes[0]
    store.close()


def test_brier_curve_criteria_and_edge(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    # Trade 1: P=0.9, favorable (win) → (0.9-1)^2 = 0.01
    _closed_trade(
        store,
        "o1",
        "AAAA",
        predicted_p=0.9,
        predicted_ev_pct=5.0,
        realized_pnl_pct=10.0,
        resolution="favorable",
        criteria=[(1, "p_favorable", 3, 3), (2, "floor", 1, 1)],
    )
    # Trade 2: P=0.7, unfavorable (loss) → (0.7-0)^2 = 0.49
    _closed_trade(
        store,
        "o2",
        "BBBB",
        predicted_p=0.7,
        predicted_ev_pct=3.0,
        realized_pnl_pct=-5.0,
        resolution="unfavorable",
        criteria=[(1, "p_favorable", 2, 3), (2, "floor", 0, 1)],
    )
    # Trade 3: inconclusive — excluded from Brier/curve/criteria, included in edge.
    _closed_trade(
        store,
        "o3",
        "CCCC",
        predicted_p=0.8,
        predicted_ev_pct=None,
        realized_pnl_pct=1.0,
        resolution="inconclusive",
        criteria=[(1, "p_favorable", 2, 3)],
    )
    r = calibration_report(store)
    assert r.sample_size == 3
    assert r.resolved_size == 2
    assert r.overall_brier_score == pytest.approx((0.01 + 0.49) / 2)
    # Curve: one point in [0.9,1.0) with win-rate 1, one in [0.7,0.8) with 0.
    by_bucket = {p.bucket_low: p for p in r.calibration_curve}
    assert by_bucket[0.9].realized_win_rate == 1.0 and by_bucket[0.9].n == 1
    assert by_bucket[0.7].realized_win_rate == 0.0 and by_bucket[0.7].n == 1
    # Criterion 1 earned on both resolved trades → 1 favorable of 2.
    assert r.per_criterion[1].resolved == 2
    assert r.per_criterion[1].hit_rate == 0.5
    # Criterion 2 earned only on the favorable trade → 1 of 1.
    assert r.per_criterion[2].resolved == 1
    assert r.per_criterion[2].hit_rate == 1.0
    # Edge: realized avg over all 3 closed; predicted avg over the 2 with EV.
    assert r.edge is not None
    assert r.edge.n == 3
    assert r.edge.avg_realized_pnl_pct == pytest.approx((10.0 - 5.0 + 1.0) / 3)
    assert r.edge.avg_predicted_ev_pct == pytest.approx(4.0)
    assert r.edge.edge_delta_pct == pytest.approx((10.0 - 5.0 + 1.0) / 3 - 4.0)
    store.close()
