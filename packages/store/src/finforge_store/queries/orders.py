"""Read helpers for the automatic paper-trading loop."""

from __future__ import annotations

from finforge_store.db import EvidenceStore


def count_open_binary_tickers(store: EvidenceStore) -> int:
    """Distinct tickers with an unresolved, capital-at-risk order (the concurrency rail).

    Statuses that are not capital-at-risk (dry-run / canceled / rejected /
    expired) are excluded via a fixed literal list — no dynamic SQL.
    """
    row = store.conn.execute(
        "SELECT COUNT(DISTINCT ticker) AS n FROM orders "
        "WHERE resolved = 0 "
        "AND status NOT IN ('dry_run', 'canceled', 'rejected', 'expired')"
    ).fetchone()
    return int(row["n"])


def get_autotrade_enabled(store: EvidenceStore) -> bool:
    row = store.conn.execute("SELECT enabled FROM autotrade_state WHERE id = 1").fetchone()
    return bool(row["enabled"]) if row is not None else False


def get_mc_gate_passed(store: EvidenceStore) -> bool:
    row = store.conn.execute("SELECT mc_gate_passed FROM autotrade_state WHERE id = 1").fetchone()
    return bool(row["mc_gate_passed"]) if row is not None else False
