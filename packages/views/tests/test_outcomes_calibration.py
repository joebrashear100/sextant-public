"""Outcome + calibration view renderers."""

from __future__ import annotations

from finforge_backtest.calibration import (
    CalibrationReport,
    CriterionHitRate,
    CurvePoint,
    EdgeSummary,
)
from finforge_store.db import EvidenceStore
from finforge_store.writers.orders import write_order
from finforge_store.writers.outcomes import (
    record_prediction,
    set_catalyst_resolution,
    update_exit,
    update_fill,
)
from finforge_views.calibration import render_calibration
from finforge_views.outcomes import render_outcomes

NOW = "2026-07-01T10:00:00+00:00"


def _store(tmp_path):  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def test_render_outcomes_empty(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    text = render_outcomes(store)
    assert "# Order outcomes" in text
    assert "No graded orders yet" in text
    store.close()


def test_render_outcomes_rows(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    write_order(
        store,
        order_id="o1",
        client_order_id="c-o1",
        broker_order_id="b-o1",
        ticker="MNKD",
        side="buy",
        notional_usd=1200,
        status="accepted",
        submitted_at=NOW,
    )
    record_prediction(
        store,
        order_id="o1",
        ticker="MNKD",
        asym_run_id=None,
        predicted_p=0.85,
        upside_to_target_pct=0.8,
        downside_to_floor_pct=0.5,
        predicted_ev_pct=60.5,
        total_points=8,
        catalyst_type="pdufa",
        catalyst_expected_date="2026-09-01",
        criteria=[(1, "p_favorable", 3, 3)],
    )
    update_fill(
        store, order_id="o1", fill_price="4.29", fill_qty="279.6", filled_at=NOW, reconciled_at=NOW
    )
    update_exit(
        store,
        order_id="o1",
        exit_price="5.15",
        exit_qty="279.6",
        exit_at="2026-09-02T14:00:00+00:00",
        realized_pnl_usd="240.45",
        realized_pnl_pct=20.05,
        reconciled_at=NOW,
    )
    set_catalyst_resolution(store, order_id="o1", resolution="favorable", reconciled_at=NOW)
    text = render_outcomes(store)
    assert "| MNKD |" in text.replace("| o1 | MNKD |", "| MNKD |") or "MNKD" in text
    assert "0.85" in text
    assert "+20.05" in text
    assert "favorable" in text
    store.close()


def test_render_calibration_full_report() -> None:
    report = CalibrationReport(
        sample_size=3,
        resolved_size=2,
        overall_brier_score=0.25,
        per_criterion={
            1: CriterionHitRate(
                criterion_id=1, name="p_favorable", resolved=2, favorable=1, hit_rate=0.5
            )
        },
        calibration_curve=[
            CurvePoint(
                bucket_low=0.9, bucket_high=1.0, predicted_mean=0.9, realized_win_rate=1.0, n=1
            )
        ],
        edge=EdgeSummary(
            n=3, avg_predicted_ev_pct=4.0, avg_realized_pnl_pct=2.0, edge_delta_pct=-2.0
        ),
        notes=[],
    )
    text = render_calibration(report)
    assert "Brier score: **0.250**" in text
    assert "p_favorable" in text and "50%" in text
    assert "0.9-1.0" in text and "|##########|" in text
    assert "avg realized P&L/trade: **+2.00%**" in text
    assert "delta (realized - predicted): **-2.00%**" in text


def test_render_calibration_withheld() -> None:
    report = CalibrationReport(
        sample_size=0,
        resolved_size=0,
        overall_brier_score=None,
        notes=["0 resolved outcome(s) < min_sample=1; report withheld."],
    )
    text = render_calibration(report)
    assert "report withheld" in text
    assert "Brier score" not in text
