"""Writers for `securities_history` — survivorship-safe universe tracking (ADR-0031).

Primitive args only (no core/orchestration imports needed) so the store stays
dependency-clean per import-linter.
"""

from __future__ import annotations

from finforge_store.db import EvidenceStore


def register_security(
    store: EvidenceStore,
    *,
    ticker: str,
    active_from: str,
    cik: str | None = None,
) -> str:
    """Register `ticker` as active from `active_from`. Idempotent on (ticker, active_from)."""
    security_id = f"{ticker}:{active_from}"
    with store.transaction() as conn:
        conn.execute(
            "INSERT INTO securities_history (security_id, ticker, cik, active_from) "
            "VALUES (?, ?, ?, ?) "
            "ON CONFLICT(security_id) DO UPDATE SET cik = excluded.cik",
            (security_id, ticker, cik, active_from),
        )
    return security_id


def close_security_period(
    store: EvidenceStore,
    *,
    ticker: str,
    active_from: str,
    active_to: str,
    delisted_reason: str | None = None,
    renamed_to: str | None = None,
) -> None:
    """Close out a ticker's active period — a delisting, acquisition, or rename."""
    security_id = f"{ticker}:{active_from}"
    with store.transaction() as conn:
        conn.execute(
            "UPDATE securities_history SET active_to = ?, delisted_reason = ?, renamed_to = ? "
            "WHERE security_id = ?",
            (active_to, delisted_reason, renamed_to, security_id),
        )
