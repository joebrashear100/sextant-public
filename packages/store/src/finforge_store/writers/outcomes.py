"""Writers for forward outcome grading (order_outcomes / order_criterion_scores).

Primitive args only (no orchestration/scorer imports) so the store stays
dependency-clean per import-linter. The scorer-aware mapping lives in
``finforge_orchestration.order_prediction``.
"""

from __future__ import annotations

from finforge_store.db import EvidenceStore


def record_prediction(
    store: EvidenceStore,
    *,
    order_id: str,
    ticker: str,
    asym_run_id: str | None,
    predicted_p: float | None,
    upside_to_target_pct: float | None,
    downside_to_floor_pct: float | None,
    predicted_ev_pct: float | None,
    total_points: int | None,
    catalyst_type: str | None,
    catalyst_expected_date: str | None,
    criteria: list[tuple[int, str, int, int]],
    correlation_id: str | None = None,
    hypothesis_id: str | None = None,
    regime_label: str | None = None,
) -> None:
    """Persist the prediction half of an order outcome, plus the criterion snapshot.

    Idempotent on ``order_id``. ``criteria`` rows are
    ``(criterion_id, name, earned, maximum)`` captured at trade time.
    ``hypothesis_id`` links the outcome to the meta-generator structure that
    produced it (nullable; the structure meta-learner joins on it). ``regime_label``
    captures the market regime at placement so edge can later be read conditioned on
    it (nullable).
    """
    with store.transaction() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO order_outcomes "
            "(order_id, ticker, asym_run_id, predicted_p, upside_to_target_pct, "
            " downside_to_floor_pct, predicted_ev_pct, total_points, catalyst_type, "
            " catalyst_expected_date, catalyst_resolution, outcome_status, correlation_id, "
            " hypothesis_id, regime_label) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', 'awaiting_fill', ?, ?, ?)",
            (
                order_id,
                ticker,
                asym_run_id,
                predicted_p,
                upside_to_target_pct,
                downside_to_floor_pct,
                predicted_ev_pct,
                total_points,
                catalyst_type,
                catalyst_expected_date,
                correlation_id,
                hypothesis_id,
                regime_label,
            ),
        )
        conn.execute("DELETE FROM order_criterion_scores WHERE order_id = ?", (order_id,))
        for criterion_id, name, earned, maximum in criteria:
            conn.execute(
                "INSERT INTO order_criterion_scores "
                "(order_id, criterion_id, name, earned, maximum) VALUES (?, ?, ?, ?, ?)",
                (order_id, criterion_id, name, earned, maximum),
            )


def update_fill(
    store: EvidenceStore,
    *,
    order_id: str,
    fill_price: str,
    fill_qty: str,
    filled_at: str,
    reconciled_at: str,
) -> None:
    """Promote ``awaiting_fill`` → ``open`` with the broker-authoritative fill."""
    with store.transaction() as conn:
        conn.execute(
            "UPDATE order_outcomes SET "
            "fill_price = ?, fill_qty = ?, filled_at = ?, "
            "outcome_status = 'open', last_reconciled_at = ? "
            "WHERE order_id = ?",
            (fill_price, fill_qty, filled_at, reconciled_at, order_id),
        )


def update_exit(
    store: EvidenceStore,
    *,
    order_id: str,
    exit_price: str,
    exit_qty: str,
    exit_at: str,
    realized_pnl_usd: str,
    realized_pnl_pct: float,
    reconciled_at: str,
) -> None:
    """Promote ``open`` → ``closed`` with the realized exit and P&L."""
    with store.transaction() as conn:
        conn.execute(
            "UPDATE order_outcomes SET "
            "exit_price = ?, exit_qty = ?, exit_at = ?, "
            "realized_pnl_usd = ?, realized_pnl_pct = ?, "
            "outcome_status = 'closed', last_reconciled_at = ? "
            "WHERE order_id = ?",
            (
                exit_price,
                exit_qty,
                exit_at,
                realized_pnl_usd,
                realized_pnl_pct,
                reconciled_at,
                order_id,
            ),
        )


def set_catalyst_resolution(
    store: EvidenceStore,
    *,
    order_id: str,
    resolution: str,
    reconciled_at: str,
) -> None:
    """Grade the catalyst outcome: favorable | unfavorable | inconclusive."""
    with store.transaction() as conn:
        conn.execute(
            "UPDATE order_outcomes SET catalyst_resolution = ?, last_reconciled_at = ? "
            "WHERE order_id = ?",
            (resolution, reconciled_at, order_id),
        )


def set_outcome_status(
    store: EvidenceStore,
    *,
    order_id: str,
    status: str,
    reconciled_at: str,
) -> None:
    """Force an outcome status (e.g. ``void`` for a day order that expired unfilled)."""
    with store.transaction() as conn:
        conn.execute(
            "UPDATE order_outcomes SET outcome_status = ?, last_reconciled_at = ? "
            "WHERE order_id = ?",
            (status, reconciled_at, order_id),
        )
