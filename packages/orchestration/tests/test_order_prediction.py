"""The order → prediction link: what the card said at trade time is persisted."""

from __future__ import annotations

from datetime import date

import pytest
from finforge_orchestration.discovery import BinaryCatalyst
from finforge_orchestration.order_prediction import (
    predicted_ev_pct,
    record_order_prediction,
)
from finforge_scorer.asymmetric import AsymmetricInputs, score_asymmetric
from finforge_store.db import EvidenceStore
from finforge_store.queries.outcomes import outcomes_awaiting_fill
from finforge_store.writers.orders import write_order

_DEPLOYABLE = AsymmetricInputs(
    ticker="MNKD",
    p_favorable=0.92,
    structural_floor_pct=0.45,
    mispricing_source="unrelated",
    catalyst_days_out=120,
    avg_dollar_volume=50_000_000.0,
    has_independent_precedent=True,
    has_primary_evidence=True,
    has_secondary_evidence=True,
    has_institutional_tailwind=True,
    has_alignment_signal=True,
    upside_to_target_pct=1.0,
    downside_to_floor_pct=0.55,
)


def _seed_order(store: EvidenceStore, order_id: str) -> None:
    write_order(
        store,
        order_id=order_id,
        client_order_id=f"c-{order_id}",
        broker_order_id=f"b-{order_id}",
        ticker="MNKD",
        side="buy",
        notional_usd=1200,
        status="accepted",
        submitted_at="2026-07-01T10:00:00+00:00",
        scorecard_run_id="asym-1",
    )


def test_predicted_ev_pct_math() -> None:
    ev = predicted_ev_pct(_DEPLOYABLE)
    assert ev is not None
    assert ev == pytest.approx((0.92 * 1.0 - 0.08 * 0.55) * 100.0)


def test_predicted_ev_pct_requires_both_legs() -> None:
    partial = _DEPLOYABLE.model_copy(update={"downside_to_floor_pct": None})
    assert predicted_ev_pct(partial) is None


def test_record_order_prediction_persists_card_and_prediction(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = EvidenceStore(tmp_path / "evidence.db")
    _seed_order(store, "ord-1")
    card = score_asymmetric(_DEPLOYABLE)
    assert card.deployable  # sanity: the fixture inputs must clear the bar
    catalyst = BinaryCatalyst(
        ticker="MNKD",
        catalyst_type="pdufa",
        event_date=date(2026, 10, 29),
        days_out=120,
    )
    record_order_prediction(
        store,
        order_id="ord-1",
        ticker="MNKD",
        asym_run_id="asym-1",
        inputs=_DEPLOYABLE,
        card=card,
        catalyst=catalyst,
        correlation_id="corr-1",
    )
    # The scorecard run is persisted...
    run = store.conn.execute(
        "SELECT * FROM asymmetric_scorecard_runs WHERE run_id = 'asym-1'"
    ).fetchone()
    assert run is not None and run["ticker"] == "MNKD"
    # ...and the immutable prediction half references it.
    rows = outcomes_awaiting_fill(store)
    assert len(rows) == 1
    row = rows[0]
    assert row["asym_run_id"] == "asym-1"
    assert row["predicted_p"] == 0.92
    assert row["total_points"] == card.total_points
    assert row["catalyst_type"] == "pdufa"
    assert row["catalyst_expected_date"] == "2026-10-29"
    n_crit = store.conn.execute(
        "SELECT COUNT(*) AS n FROM order_criterion_scores WHERE order_id = 'ord-1'"
    ).fetchone()["n"]
    assert n_crit == len(card.criteria)
    store.close()


def test_record_order_prediction_without_catalyst(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = EvidenceStore(tmp_path / "evidence.db")
    _seed_order(store, "ord-2")
    card = score_asymmetric(_DEPLOYABLE)
    record_order_prediction(
        store,
        order_id="ord-2",
        ticker="MNKD",
        asym_run_id="asym-1",
        inputs=_DEPLOYABLE,
        card=card,
    )
    row = outcomes_awaiting_fill(store)[0]
    assert row["catalyst_type"] is None
    assert row["catalyst_expected_date"] is None
    store.close()
