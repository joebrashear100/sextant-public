"""Reconciliation: fills, voids, exits, catalyst resolution — all against a fake reader."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from finforge_orchestration.reconcile import BrokerReader, run_reconciliation
from finforge_store.db import EvidenceStore
from finforge_store.queries.orders import count_open_binary_tickers
from finforge_store.queries.outcomes import closed_outcomes, open_outcomes
from finforge_store.writers.orders import write_order
from finforge_store.writers.outcomes import record_prediction, update_fill

TODAY = datetime(2026, 9, 5, 21, 0, tzinfo=UTC)  # after the 2026-09-01 catalyst
NOW = "2026-07-01T10:00:00+00:00"


class FakeReader:
    """In-memory BrokerReader; each field maps a lookup to its canned answer."""

    def __init__(
        self,
        *,
        orders: dict[str, dict[str, Any]] | None = None,
        positions: list[dict[str, Any]] | None = None,
        activities: list[dict[str, Any]] | None = None,
        last: dict[str, float] | None = None,
    ) -> None:
        self._orders = orders or {}
        self._positions = positions or []
        self._activities = activities or []
        self._last = last or {}

    def list_positions(self) -> list[dict[str, Any]]:
        return self._positions

    def get_order_by_client_id(self, client_order_id: str) -> dict[str, Any] | None:
        return self._orders.get(client_order_id)

    def list_fill_activities(self, *, after: str) -> list[dict[str, Any]]:
        return self._activities

    def latest_price(self, symbol: str) -> float | None:
        return self._last.get(symbol)


def _store(tmp_path) -> EvidenceStore:  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def _seed(
    store: EvidenceStore,
    order_id: str,
    ticker: str,
    *,
    catalyst_date: str | None = "2026-09-01",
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
        predicted_p=0.85,
        upside_to_target_pct=0.8,
        downside_to_floor_pct=0.5,
        predicted_ev_pct=60.5,
        total_points=8,
        catalyst_type="pdufa",
        catalyst_expected_date=catalyst_date,
        criteria=[(1, "p_favorable", 3, 3)],
    )


def test_reader_protocol_satisfied() -> None:
    assert isinstance(FakeReader(), BrokerReader)


def test_fill_promotes_awaiting_to_open(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed(store, "o1", "MNKD")
    reader = FakeReader(
        orders={
            "c-o1": {
                "status": "filled",
                "filled_at": "2026-07-01T13:30:00Z",
                "filled_avg_price": "4.29",
                "filled_qty": "279.6",
            }
        },
        positions=[{"symbol": "MNKD"}],  # still held → no exit yet
    )
    report = run_reconciliation(store, reader, today=TODAY)
    assert report.fills == ["MNKD"]
    rows = open_outcomes(store)
    assert len(rows) == 1 and rows[0]["fill_price"] == "4.29"
    store.close()


def test_expired_day_order_voids_and_releases_rail(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed(store, "o1", "MNKD")
    assert count_open_binary_tickers(store) == 1  # rail held before reconcile
    reader = FakeReader(orders={"c-o1": {"status": "expired", "filled_at": None}})
    report = run_reconciliation(store, reader, today=TODAY)
    assert report.voided == ["MNKD"]
    assert count_open_binary_tickers(store) == 0  # rail released
    store.close()


def test_exit_from_sell_activities_computes_pnl(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed(store, "o1", "MNKD")
    update_fill(
        store, order_id="o1", fill_price="4.00", fill_qty="250", filled_at=NOW, reconciled_at=NOW
    )
    reader = FakeReader(
        positions=[],  # MNKD left the book
        activities=[
            {"symbol": "MNKD", "side": "sell", "price": "5.00", "qty": "250"},
            {"symbol": "OTHER", "side": "sell", "price": "1.00", "qty": "1"},
        ],
    )
    report = run_reconciliation(store, reader, today=TODAY)
    assert len(report.exits) == 1 and report.exits[0].startswith("MNKD")
    row = closed_outcomes(store)[0]
    assert float(row["exit_price"]) == 5.0
    assert row["realized_pnl_pct"] == 25.0
    assert float(row["realized_pnl_usd"]) == 250.0
    assert count_open_binary_tickers(store) == 0
    # Closed after the catalyst with +25% → favorable, same pass.
    assert row["order_id"] in {r["order_id"] for r in closed_outcomes(store)}
    assert closed_outcomes(store)[0]["catalyst_resolution"] == "favorable"
    store.close()


def test_exit_falls_back_to_latest_price(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed(store, "o1", "MNKD")
    update_fill(
        store, order_id="o1", fill_price="4.00", fill_qty="250", filled_at=NOW, reconciled_at=NOW
    )
    reader = FakeReader(positions=[], activities=[], last={"MNKD": 3.60})
    run_reconciliation(store, reader, today=TODAY)
    row = closed_outcomes(store)[0]
    assert row["realized_pnl_pct"] == pytest.approx(-10.0)
    assert row["catalyst_resolution"] == "unfavorable"
    store.close()


def test_stop_out_before_catalyst_is_inconclusive(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed(store, "o1", "MNKD")  # catalyst 2026-09-01
    update_fill(
        store, order_id="o1", fill_price="4.00", fill_qty="250", filled_at=NOW, reconciled_at=NOW
    )
    reader = FakeReader(positions=[], activities=[], last={"MNKD": 3.00})
    early = datetime(2026, 8, 1, 21, 0, tzinfo=UTC)  # exits (and grades) pre-catalyst
    run_reconciliation(store, reader, today=early)
    assert closed_outcomes(store)[0]["catalyst_resolution"] == "inconclusive"
    store.close()


def test_small_pnl_after_catalyst_is_inconclusive(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed(store, "o1", "MNKD")
    update_fill(
        store, order_id="o1", fill_price="4.00", fill_qty="250", filled_at=NOW, reconciled_at=NOW
    )
    reader = FakeReader(positions=[], activities=[], last={"MNKD": 4.04})  # +1%
    run_reconciliation(store, reader, today=TODAY)
    assert closed_outcomes(store)[0]["catalyst_resolution"] == "inconclusive"
    store.close()


def _seed_non_catalyst(store: EvidenceStore, order_id: str, ticker: str) -> None:
    """A row shaped like an options-positioning (or lab) placement: no catalyst date."""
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
        predicted_p=None,
        upside_to_target_pct=None,
        downside_to_floor_pct=None,
        predicted_ev_pct=None,
        total_points=None,
        catalyst_type=None,
        catalyst_expected_date=None,
        criteria=[],
        hypothesis_id=None,  # linkage isn't what this helper's tests are verifying
    )


def test_non_catalyst_outcome_grades_immediately_by_pnl_sign(tmp_path) -> None:  # type: ignore[no-untyped-def]
    """ADR-0034: a row with no catalyst date (e.g. options_positioning) is not stuck
    'inconclusive' forever - it grades on realized P&L sign at exit, same threshold."""
    store = _store(tmp_path)
    _seed_non_catalyst(store, "o1", "MNKD")
    update_fill(
        store, order_id="o1", fill_price="4.00", fill_qty="250", filled_at=NOW, reconciled_at=NOW
    )
    reader = FakeReader(positions=[], activities=[], last={"MNKD": 5.00})  # +25%
    # Reconciles well BEFORE any hypothetical catalyst date - there is none to wait for.
    early = datetime(2026, 7, 2, 9, 0, tzinfo=UTC)
    run_reconciliation(store, reader, today=early)
    assert closed_outcomes(store)[0]["catalyst_resolution"] == "favorable"
    store.close()


def test_non_catalyst_small_pnl_is_still_inconclusive(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_non_catalyst(store, "o1", "MNKD")
    update_fill(
        store, order_id="o1", fill_price="4.00", fill_qty="250", filled_at=NOW, reconciled_at=NOW
    )
    reader = FakeReader(positions=[], activities=[], last={"MNKD": 4.04})  # +1%, below threshold
    run_reconciliation(store, reader, today=datetime(2026, 7, 2, 9, 0, tzinfo=UTC))
    assert closed_outcomes(store)[0]["catalyst_resolution"] == "inconclusive"
    store.close()


def test_fail_soft_per_order(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed(store, "o1", "AAAA")
    _seed(store, "o2", "BBBB")

    class ExplodingReader(FakeReader):
        def get_order_by_client_id(self, client_order_id: str) -> dict[str, Any] | None:
            if client_order_id == "c-o1":
                raise RuntimeError("broker hiccup")
            return {
                "status": "filled",
                "filled_at": "2026-07-01T13:30:00Z",
                "filled_avg_price": "10",
                "filled_qty": "100",
            }

    reader = ExplodingReader(positions=[{"symbol": "BBBB"}])
    report = run_reconciliation(store, reader, today=TODAY)
    assert report.fills == ["BBBB"]  # o2 still processed
    assert any("AAAA" in e for e in report.errors)
    store.close()
