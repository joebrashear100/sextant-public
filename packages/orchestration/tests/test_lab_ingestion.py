"""Phase 2: bridging the mechanical strategy lab into the typed store."""

from __future__ import annotations

from datetime import UTC, datetime

from finforge_orchestration.lab_ingestion import ingest_lab_ledger
from finforge_orchestration.recalibration import recalibrate_structure_edge
from finforge_store.db import EvidenceStore
from finforge_store.queries.hypotheses import (
    all_hypotheses,
    resolved_outcomes_by_structure_feature,
)

NOW = datetime(2026, 7, 3, 12, tzinfo=UTC)


def _store(tmp_path) -> EvidenceStore:  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def _trade(tid: str, strategy: str, symbol: str, pnl_pct: float, status: str = "closed") -> dict:  # type: ignore[type-arg]
    return {
        "id": tid,
        "strategy": strategy,
        "symbol": symbol,
        "entry_date": "2026-06-01T14:30:00+00:00",
        "entry_price": 100.0,
        "notional": 1000,
        "status": status,
        "exit_date": "2026-06-05T14:30:00+00:00",
        "pnl_pct": pnl_pct,
        "pnl_usd": pnl_pct * 10,
    }


def test_closed_trades_become_linked_graded_outcomes(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    rows = [
        _trade("t1", "rsi2_meanrev", "AAPL", 3.0),
        _trade("t2", "rsi2_meanrev", "MSFT", -2.0),
        _trade("t3", "breakout_momo", "NVDA", 5.0),
        _trade("t4", "breakout_momo", "AMD", 1.0, status="open"),  # skipped
    ]
    report = ingest_lab_ledger(store, rows, now=NOW)
    assert report.ingested == 3
    assert report.skipped_open == 1
    assert report.strategies == ["breakout_momo", "rsi2_meanrev"]

    # Two mechanical hypotheses persisted, route mechanical_lab.
    hyps = {h["hypothesis_id"]: h for h in all_hypotheses(store)}
    assert set(hyps) == {"lab-rsi2_meanrev", "lab-breakout_momo"}
    assert hyps["lab-rsi2_meanrev"]["route"] == "mechanical_lab"

    # Outcomes are graded by PnL sign and linked to the right hypothesis.
    rows_out = store.conn.execute(
        "SELECT order_id, hypothesis_id, catalyst_resolution, outcome_status, predicted_p, "
        "catalyst_type FROM order_outcomes ORDER BY order_id"
    ).fetchall()
    assert len(rows_out) == 3
    by_order = {r["order_id"]: r for r in rows_out}
    assert by_order["lab-t1"]["catalyst_resolution"] == "favorable"
    assert by_order["lab-t2"]["catalyst_resolution"] == "unfavorable"
    assert by_order["lab-t1"]["hypothesis_id"] == "lab-rsi2_meanrev"
    # Kept out of the binary surfaces: no predicted_p, no catalyst_type, terminal.
    assert by_order["lab-t1"]["predicted_p"] is None
    assert by_order["lab-t1"]["catalyst_type"] is None
    assert by_order["lab-t1"]["outcome_status"] == "closed"
    store.close()


def test_structure_edge_learns_from_lab_trades(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    # 5 rsi2 trades (4 win) -> clears MIN_SAMPLE; strategy + pooled features learn.
    rows = [_trade(f"t{i}", "rsi2_meanrev", "AAPL", 2.0 if i < 4 else -1.0) for i in range(5)]
    ingest_lab_ledger(store, rows, now=NOW)
    grouped = {f: (n, k) for f, n, k in resolved_outcomes_by_structure_feature(store)}
    assert grouped["strategy:rsi2_meanrev"] == (5, 4)
    assert grouped["mechanical"] == (5, 4)  # pooled

    report = recalibrate_structure_edge(store, now=NOW)
    learned = {p.feature for p in report.published}
    assert "strategy:rsi2_meanrev" in learned
    assert "mechanical" in learned
    store.close()


def test_ingestion_is_idempotent(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    rows = [_trade("t1", "rsi2_meanrev", "AAPL", 3.0), _trade("t2", "rsi2_meanrev", "MSFT", -2.0)]
    ingest_lab_ledger(store, rows, now=NOW)
    ingest_lab_ledger(store, rows, now=NOW)  # re-ingest same ledger
    n = store.conn.execute("SELECT COUNT(*) AS c FROM order_outcomes").fetchone()["c"]
    assert n == 2  # not doubled
    store.close()


def test_row_missing_fields_is_skipped(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    rows = [
        {"id": "t1", "strategy": "s", "symbol": "AAA", "status": "closed"},  # no pnl_pct
        _trade("t2", "s", "BBB", 4.0),
    ]
    report = ingest_lab_ledger(store, rows, now=NOW)
    assert report.ingested == 1  # the malformed row dropped, the good one kept
    store.close()
