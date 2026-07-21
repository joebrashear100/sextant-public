"""Read helpers for forward outcome grading. Plain dict rows, no model imports."""

from __future__ import annotations

from typing import Any

from finforge_store.db import EvidenceStore

_BASE = (
    "SELECT o.*, ord.client_order_id, ord.status AS order_status, ord.dry_run "
    "FROM order_outcomes AS o JOIN orders AS ord ON ord.order_id = o.order_id "
)


def outcomes_awaiting_fill(store: EvidenceStore) -> list[dict[str, Any]]:
    cur = store.conn.execute(_BASE + "WHERE o.outcome_status = 'awaiting_fill'")
    return [dict(r) for r in cur.fetchall()]


def open_outcomes(store: EvidenceStore) -> list[dict[str, Any]]:
    cur = store.conn.execute(_BASE + "WHERE o.outcome_status = 'open'")
    return [dict(r) for r in cur.fetchall()]


def closed_outcomes(store: EvidenceStore) -> list[dict[str, Any]]:
    cur = store.conn.execute(_BASE + "WHERE o.outcome_status = 'closed'")
    return [dict(r) for r in cur.fetchall()]


def all_outcomes(store: EvidenceStore) -> list[dict[str, Any]]:
    cur = store.conn.execute(_BASE + "ORDER BY o.order_id")
    return [dict(r) for r in cur.fetchall()]


def criterion_hit_rows(store: EvidenceStore) -> list[dict[str, Any]]:
    """Closed-outcome criterion rows (from the v_criterion_hits view)."""
    cur = store.conn.execute("SELECT * FROM v_criterion_hits")
    return [dict(r) for r in cur.fetchall()]
