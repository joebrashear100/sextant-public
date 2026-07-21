"""Read helpers for v2.0 asymmetric scorecard runs.

Returns plain dicts (no ``finforge_scorer`` import) so the store stays free of
the scorer dependency that import-linter forbids. Views/trace consume these.
"""

from __future__ import annotations

from typing import Any

from finforge_store.db import EvidenceStore


def get_asymmetric_scorecard(store: EvidenceStore, run_id: str) -> dict[str, Any] | None:
    """Return a run with its criterion points and gates, or None if absent."""
    row = store.conn.execute(
        "SELECT * FROM asymmetric_scorecard_runs WHERE run_id = ?", (run_id,)
    ).fetchone()
    if row is None:
        return None
    run = dict(row)
    run["criteria"] = [
        dict(r)
        for r in store.conn.execute(
            "SELECT criterion_id, name, earned, maximum, rationale "
            "FROM asymmetric_criterion_points WHERE run_id = ? ORDER BY criterion_id",
            (run_id,),
        ).fetchall()
    ]
    run["gates"] = [
        dict(r)
        for r in store.conn.execute(
            "SELECT kind, gate_id, name, triggered, rationale "
            "FROM asymmetric_gates WHERE run_id = ? ORDER BY kind, gate_id",
            (run_id,),
        ).fetchall()
    ]
    return run


def latest_asymmetric_for_ticker(store: EvidenceStore, ticker: str) -> dict[str, Any] | None:
    """Most recent asymmetric run for a ticker (with points/gates), or None."""
    row = store.conn.execute(
        "SELECT run_id FROM asymmetric_scorecard_runs WHERE ticker = ? "
        "ORDER BY run_at DESC LIMIT 1",
        (ticker,),
    ).fetchone()
    if row is None:
        return None
    return get_asymmetric_scorecard(store, row["run_id"])
