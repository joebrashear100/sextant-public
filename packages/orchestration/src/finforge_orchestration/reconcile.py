"""Reconciliation: grade placed orders against the broker's authoritative record.

One pass, three promotions, all fail-soft per order (one bad symbol never
aborts the batch):

1. **Fills** — every ``awaiting_fill`` outcome is looked up by client_order_id;
   filled orders promote to ``open`` with the broker's fill price/qty; day
   orders that died unfilled (canceled/rejected/expired) promote to ``void``
   and release the concurrency rail.
2. **Exits** — every ``open`` outcome whose ticker has left the position book
   promotes to ``closed``: exit price from FILL activities (authoritative sell
   record), falling back to the latest trade price; realized P&L is computed
   and the ``orders`` row is marked resolved (releasing the rail).
3. **Resolutions** — every ``closed``-but-``pending`` outcome is graded. A
   catalyst-gated outcome waits for its named event: closed BEFORE the catalyst
   = ``inconclusive`` (a stop-out says nothing about the catalyst thesis);
   on/after it, P&L beyond ±``RESOLUTION_PNL_THRESHOLD_PCT`` grades
   favorable/unfavorable. A non-catalyst outcome (e.g. ``options_positioning``,
   ADR-0034, which has no event date to wait for) grades on the same P&L
   threshold immediately at exit.

This mirrors what ``scripts/strategy_lab.py`` does for the probe ledger, but
store-backed and broker-authoritative — it is the data source for
``finforge_backtest.calibration``.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Protocol, runtime_checkable

from finforge_core.logging import get_logger
from finforge_store.db import EvidenceStore
from finforge_store.queries.outcomes import (
    closed_outcomes,
    open_outcomes,
    outcomes_awaiting_fill,
)
from finforge_store.writers.outcomes import (
    set_catalyst_resolution,
    set_outcome_status,
    update_exit,
    update_fill,
)
from pydantic import BaseModel, ConfigDict, Field

logger = get_logger("orchestration.reconcile")

RESOLUTION_PNL_THRESHOLD_PCT = 2.0  # |P&L| beyond this grades favorable/unfavorable
TERMINAL_UNFILLED = frozenset({"canceled", "rejected", "expired"})


@runtime_checkable
class BrokerReader(Protocol):
    """The read-only broker seam reconciliation depends on (see AlpacaReadClient)."""

    def list_positions(self) -> list[dict[str, Any]]: ...

    def get_order_by_client_id(self, client_order_id: str) -> dict[str, Any] | None: ...

    def list_fill_activities(self, *, after: str) -> list[dict[str, Any]]: ...

    def latest_price(self, symbol: str) -> float | None: ...


class ReconcileReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    run_at: str
    fills: list[str] = Field(default_factory=list)
    voided: list[str] = Field(default_factory=list)
    exits: list[str] = Field(default_factory=list)
    resolutions: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


def _mark_order_resolved(store: EvidenceStore, order_id: str) -> None:
    """Release the concurrency rail: ``count_open_binary_tickers`` filters on resolved=0."""
    with store.transaction() as conn:
        conn.execute("UPDATE orders SET resolved = 1 WHERE order_id = ?", (order_id,))


def _exit_from_activities(
    reader: BrokerReader, *, ticker: str, filled_at: str
) -> tuple[float, float] | None:
    """(exit_price, exit_qty) from sell FILL activities; None when there are none."""
    sells = [
        a
        for a in reader.list_fill_activities(after=filled_at)
        if str(a.get("symbol", "")) == ticker and str(a.get("side", "")) == "sell"
    ]
    if not sells:
        return None
    qty = sum(float(a["qty"]) for a in sells)
    if qty <= 0:
        return None
    notional = sum(float(a["price"]) * float(a["qty"]) for a in sells)
    return notional / qty, qty


def _reconcile_fills(
    store: EvidenceStore, reader: BrokerReader, *, now_iso: str, report: dict[str, list[str]]
) -> None:
    for row in outcomes_awaiting_fill(store):
        ticker = str(row["ticker"])
        try:
            order = reader.get_order_by_client_id(str(row["client_order_id"]))
            if order is None:
                continue
            if order.get("filled_at"):
                update_fill(
                    store,
                    order_id=str(row["order_id"]),
                    fill_price=str(order["filled_avg_price"]),
                    fill_qty=str(order["filled_qty"]),
                    filled_at=str(order["filled_at"]),
                    reconciled_at=now_iso,
                )
                report["fills"].append(ticker)
            elif str(order.get("status", "")) in TERMINAL_UNFILLED:
                set_outcome_status(
                    store, order_id=str(row["order_id"]), status="void", reconciled_at=now_iso
                )
                _mark_order_resolved(store, str(row["order_id"]))
                report["voided"].append(ticker)
        except Exception as exc:
            logger.warning("reconcile_fill_failed", ticker=ticker, error=str(exc))
            report["errors"].append(f"fill:{ticker}: {exc}")


def _reconcile_exits(
    store: EvidenceStore, reader: BrokerReader, *, now_iso: str, report: dict[str, list[str]]
) -> None:
    rows = open_outcomes(store)
    if not rows:
        return  # nothing open — skip the broker round-trip entirely
    try:
        held = {str(p.get("symbol", "")) for p in reader.list_positions()}
    except Exception as exc:
        logger.warning("reconcile_positions_failed", error=str(exc))
        report["errors"].append(f"positions: {exc}")
        return
    for row in rows:
        ticker = str(row["ticker"])
        if ticker in held:
            continue
        try:
            fill_price = float(row["fill_price"])
            fill_qty = float(row["fill_qty"])
            found = _exit_from_activities(reader, ticker=ticker, filled_at=str(row["filled_at"]))
            if found is not None:
                exit_price, exit_qty = found
            else:
                last = reader.latest_price(ticker)
                if last is None:
                    raise RuntimeError("no sell activities and no latest price")
                exit_price, exit_qty = last, fill_qty
            pnl_usd = (exit_price - fill_price) * fill_qty
            pnl_pct = (exit_price / fill_price - 1.0) * 100.0
            update_exit(
                store,
                order_id=str(row["order_id"]),
                exit_price=f"{exit_price:.6f}",
                exit_qty=f"{exit_qty:.6f}",
                exit_at=now_iso,
                realized_pnl_usd=f"{pnl_usd:.2f}",
                realized_pnl_pct=pnl_pct,
                reconciled_at=now_iso,
            )
            _mark_order_resolved(store, str(row["order_id"]))
            report["exits"].append(f"{ticker} {pnl_pct:+.2f}%")
        except Exception as exc:
            logger.warning("reconcile_exit_failed", ticker=ticker, error=str(exc))
            report["errors"].append(f"exit:{ticker}: {exc}")


def _grade_by_pnl(pnl: Any) -> str:
    """favorable | unfavorable | inconclusive from realized P&L sign vs. the threshold."""
    if pnl is None or abs(float(pnl)) < RESOLUTION_PNL_THRESHOLD_PCT:
        return "inconclusive"  # too small a move to call the thesis either way
    return "favorable" if float(pnl) > 0 else "unfavorable"


def _grade(row: dict[str, Any], *, today: date) -> str | None:
    """Resolution for one closed outcome, or None to leave it pending.

    A row with no ``catalyst_expected_date`` belongs to a non-catalyst route
    (e.g. ``options_positioning``, ADR-0034) that has no event date to key off
    of — it grades directly on realized P&L sign at exit rather than being
    permanently stuck ``inconclusive`` for lack of an event. A catalyst-gated
    row keeps its existing, unchanged behavior: graded only on/after its named
    event, with a pre-event stop-out read as inconclusive regardless of P&L.
    """
    expected = row.get("catalyst_expected_date")
    if not expected:
        return _grade_by_pnl(row.get("realized_pnl_pct"))
    catalyst_date = date.fromisoformat(str(expected))
    exit_at = row.get("exit_at")
    exited = datetime.fromisoformat(str(exit_at)).date() if exit_at else today
    if exited < catalyst_date:
        return "inconclusive"  # stop-out before the event says nothing about the thesis
    if today < catalyst_date:
        return None  # closed rows shouldn't precede the catalyst; wait it out
    return _grade_by_pnl(row.get("realized_pnl_pct"))


def _reconcile_resolutions(
    store: EvidenceStore, *, today: date, now_iso: str, report: dict[str, list[str]]
) -> None:
    for row in closed_outcomes(store):
        if str(row.get("catalyst_resolution")) != "pending":
            continue
        resolution = _grade(row, today=today)
        if resolution is None:
            continue
        set_catalyst_resolution(
            store, order_id=str(row["order_id"]), resolution=resolution, reconciled_at=now_iso
        )
        report["resolutions"].append(f"{row['ticker']}: {resolution}")


def run_reconciliation(
    store: EvidenceStore, reader: BrokerReader, *, today: datetime
) -> ReconcileReport:
    """Run one full reconciliation pass. See module docstring for the three phases."""
    now_iso = today.isoformat()
    buckets: dict[str, list[str]] = {
        "fills": [],
        "voided": [],
        "exits": [],
        "resolutions": [],
        "errors": [],
    }
    _reconcile_fills(store, reader, now_iso=now_iso, report=buckets)
    _reconcile_exits(store, reader, now_iso=now_iso, report=buckets)
    _reconcile_resolutions(store, today=today.date(), now_iso=now_iso, report=buckets)
    logger.info(
        "reconcile_done",
        fills=len(buckets["fills"]),
        voided=len(buckets["voided"]),
        exits=len(buckets["exits"]),
        resolutions=len(buckets["resolutions"]),
        errors=len(buckets["errors"]),
    )
    return ReconcileReport(run_at=now_iso, **buckets)
