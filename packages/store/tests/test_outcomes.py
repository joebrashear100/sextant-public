"""Outcome-grading store layer: migration, writers round-trip, queries filter."""

from __future__ import annotations

from finforge_store.db import EvidenceStore
from finforge_store.queries.outcomes import (
    all_outcomes,
    closed_outcomes,
    criterion_hit_rows,
    open_outcomes,
    outcomes_awaiting_fill,
)
from finforge_store.writers.orders import write_order
from finforge_store.writers.outcomes import (
    record_prediction,
    set_catalyst_resolution,
    set_outcome_status,
    update_exit,
    update_fill,
)

NOW = "2026-07-01T10:00:00+00:00"


def _store(tmp_path) -> EvidenceStore:  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def _seed_order(store: EvidenceStore, order_id: str = "o1", ticker: str = "MNKD") -> None:
    write_order(
        store,
        order_id=order_id,
        client_order_id=f"c-{order_id}",
        broker_order_id=f"b-{order_id}",
        ticker=ticker,
        side="buy",
        notional_usd=1200,
        status="accepted",
        submitted_at=NOW,
    )


def _seed_prediction(store: EvidenceStore, order_id: str = "o1", ticker: str = "MNKD") -> None:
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
        catalyst_expected_date="2026-09-01",
        criteria=[(1, "p_favorable", 3, 3), (2, "structural_floor", 1, 1)],
    )


def test_migration_0004_creates_tables_and_views(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    tables = {
        r["name"]
        for r in store.conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    views = {
        r["name"] for r in store.conn.execute("SELECT name FROM sqlite_master WHERE type = 'view'")
    }
    assert {"order_outcomes", "order_criterion_scores"} <= tables
    assert {"v_closed_outcomes", "v_criterion_hits"} <= views
    store.close()


def test_record_prediction_roundtrip(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_order(store)
    _seed_prediction(store)
    rows = outcomes_awaiting_fill(store)
    assert len(rows) == 1
    row = rows[0]
    assert row["ticker"] == "MNKD"
    assert row["predicted_p"] == 0.85
    assert row["predicted_ev_pct"] == 60.5
    assert row["catalyst_expected_date"] == "2026-09-01"
    assert row["client_order_id"] == "c-o1"  # joined from orders
    crit = store.conn.execute(
        "SELECT COUNT(*) AS n FROM order_criterion_scores WHERE order_id = 'o1'"
    ).fetchone()
    assert crit["n"] == 2
    # Idempotent on order_id: re-recording replaces, not duplicates.
    _seed_prediction(store)
    assert len(outcomes_awaiting_fill(store)) == 1
    store.close()


def test_fill_exit_lifecycle(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_order(store)
    _seed_prediction(store)
    update_fill(
        store, order_id="o1", fill_price="4.29", fill_qty="279.6", filled_at=NOW, reconciled_at=NOW
    )
    assert not outcomes_awaiting_fill(store)
    assert len(open_outcomes(store)) == 1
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
    assert not open_outcomes(store)
    closed = closed_outcomes(store)
    assert len(closed) == 1
    assert closed[0]["realized_pnl_pct"] == 20.05
    set_catalyst_resolution(store, order_id="o1", resolution="favorable", reconciled_at=NOW)
    assert closed_outcomes(store)[0]["catalyst_resolution"] == "favorable"
    hits = criterion_hit_rows(store)
    assert len(hits) == 2  # only closed outcomes surface in v_criterion_hits
    assert all(h["catalyst_resolution"] == "favorable" for h in hits)
    store.close()


def test_void_status(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_order(store)
    _seed_prediction(store)
    set_outcome_status(store, order_id="o1", status="void", reconciled_at=NOW)
    assert not outcomes_awaiting_fill(store)
    assert all_outcomes(store)[0]["outcome_status"] == "void"
    assert not criterion_hit_rows(store)  # void never reaches the hit view
    store.close()
