"""Persist the prediction an order was placed on (the order → scorecard link).

Before this module existed the loop computed ``AsymmetricInputs`` /
``AsymmetricScorecard`` for every placement and then threw them away — the
predicted probability was never stored, so "when the framework said P=0.72,
how often did it win?" was unanswerable. This closes that loop at trade time.

Lives in ``orchestration`` (not ``store``) because it maps scorer types to
rows and import-linter forbids the store from importing the scorer — the same
reasoning as ``persistence.py``.
"""

from __future__ import annotations

from finforge_scorer.asymmetric import AsymmetricInputs, AsymmetricScorecard
from finforge_store.db import EvidenceStore
from finforge_store.writers.outcomes import record_prediction

from finforge_orchestration.discovery import BinaryCatalyst
from finforge_orchestration.persistence import write_asymmetric_scorecard


def predicted_ev_pct(inputs: AsymmetricInputs) -> float | None:
    """EV per trade implied by the prediction: ``p*up - (1-p)*down`` (as %).

    Returns None when the upside/downside legs aren't both known — an EV of
    convenience would poison the edge summary downstream.
    """
    up = inputs.upside_to_target_pct
    down = inputs.downside_to_floor_pct
    if up is None or down is None:
        return None
    p = inputs.p_favorable
    return (p * up - (1.0 - p) * down) * 100.0


def record_order_prediction(
    store: EvidenceStore,
    *,
    order_id: str,
    ticker: str,
    asym_run_id: str,
    inputs: AsymmetricInputs,
    card: AsymmetricScorecard,
    catalyst: BinaryCatalyst | None = None,
    correlation_id: str | None = None,
    hypothesis_id: str | None = None,
    regime_label: str | None = None,
) -> str:
    """Persist the scorecard run AND the immutable prediction half of the outcome.

    Call AFTER ``write_order`` (the outcomes row references ``orders.order_id``).
    Idempotent on ``order_id`` / ``asym_run_id``. ``hypothesis_id`` (when the
    placement was driven by a compiled meta-generator hypothesis) is stamped onto
    the outcome so the structure meta-learner can credit the realized result back
    to the structure that produced it.
    """
    write_asymmetric_scorecard(store, card, run_id=asym_run_id, correlation_id=correlation_id)
    record_prediction(
        store,
        order_id=order_id,
        ticker=ticker,
        asym_run_id=asym_run_id,
        predicted_p=inputs.p_favorable,
        upside_to_target_pct=inputs.upside_to_target_pct,
        downside_to_floor_pct=inputs.downside_to_floor_pct,
        predicted_ev_pct=predicted_ev_pct(inputs),
        total_points=card.total_points,
        catalyst_type=catalyst.catalyst_type if catalyst is not None else None,
        catalyst_expected_date=(catalyst.event_date.isoformat() if catalyst is not None else None),
        criteria=[(cp.criterion_id, cp.name, cp.earned, cp.maximum) for cp in card.criteria],
        correlation_id=correlation_id,
        hypothesis_id=hypothesis_id,
        regime_label=regime_label,
    )
    return order_id
