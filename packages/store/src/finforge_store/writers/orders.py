"""Writers for the automatic paper-trading loop: orders, cycle audit, state.

Primitive args only (no orchestration/scorer imports) so the store stays
dependency-clean per import-linter.
"""

from __future__ import annotations

from finforge_store.db import EvidenceStore


def write_order(
    store: EvidenceStore,
    *,
    order_id: str,
    client_order_id: str,
    broker_order_id: str,
    ticker: str,
    side: str,
    notional_usd: int,
    status: str,
    submitted_at: str,
    scorecard_run_id: str | None = None,
    dry_run: bool = False,
    correlation_id: str | None = None,
) -> None:
    with store.transaction() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO orders "
            "(order_id, client_order_id, broker_order_id, ticker, side, notional_usd, "
            " status, scorecard_run_id, dry_run, resolved, submitted_at, correlation_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)",
            (
                order_id,
                client_order_id,
                broker_order_id,
                ticker,
                side,
                notional_usd,
                status,
                scorecard_run_id,
                1 if dry_run else 0,
                submitted_at,
                correlation_id,
            ),
        )


def write_autotrade_run(
    store: EvidenceStore,
    *,
    run_id: str,
    started_at: str,
    finished_at: str | None,
    candidates_seen: int,
    placed: int,
    skipped_json: str,
    reason: str,
    correlation_id: str | None = None,
) -> None:
    with store.transaction() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO autotrade_runs "
            "(run_id, started_at, finished_at, candidates_seen, placed, skipped_json, "
            " reason, correlation_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                run_id,
                started_at,
                finished_at,
                candidates_seen,
                placed,
                skipped_json,
                reason,
                correlation_id,
            ),
        )


def set_autotrade_state(
    store: EvidenceStore,
    *,
    enabled: bool | None = None,
    mc_gate_passed: bool | None = None,
    updated_at: str | None = None,
) -> None:
    """Update the kill switch and/or the Monte Carlo gate. Only provided fields change.

    Static SQL with COALESCE keeps any column whose argument is None at its
    current value — no dynamically-built statement.
    """
    enabled_v = None if enabled is None else (1 if enabled else 0)
    mc_v = None if mc_gate_passed is None else (1 if mc_gate_passed else 0)
    with store.transaction() as conn:
        conn.execute(
            "UPDATE autotrade_state SET "
            "enabled = COALESCE(?, enabled), "
            "mc_gate_passed = COALESCE(?, mc_gate_passed), "
            "updated_at = COALESCE(?, updated_at) "
            "WHERE id = 1",
            (enabled_v, mc_v, updated_at),
        )
