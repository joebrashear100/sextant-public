"""Point-in-time queries: what was knowable, and what was tradeable, as of a moment.

The discipline this module depends on (ADR-0031): ``observed_at`` on a Fact must be
the publication timestamp of the specific observation, never the period it describes.
Given that, filtering on ``observed_at <= as_of`` is sufficient for correct
point-in-time replay — a restatement is naturally a new Fact with its own later
``observed_at``, so an ``as_of`` cutoff before that date simply never sees it.
"""

from __future__ import annotations

from datetime import datetime

from finforge_store.db import EvidenceStore
from finforge_store.queries.facts import _FactType, _row_to_fact


def facts_as_of(
    store: EvidenceStore,
    ticker: str,
    as_of: datetime,
    *,
    kind: str | None = None,
    limit: int = 10_000,
) -> list[_FactType]:
    """Facts for `ticker` observed at or before `as_of`, oldest first.

    SQL-pushed against the ``(ticker, observed_at)`` index — not a Python-side filter
    over the full history — so this scales to a multi-year point-in-time scan.
    Chronological order is the natural order for feeding a scorer a fact stream "as
    it became known."
    """
    cutoff_iso = as_of.isoformat()
    if kind:
        cur = store.conn.execute(
            "SELECT * FROM facts WHERE ticker = ? AND kind = ? AND observed_at <= ? "
            "ORDER BY observed_at ASC LIMIT ?",
            (ticker, kind, cutoff_iso, limit),
        )
    else:
        cur = store.conn.execute(
            "SELECT * FROM facts WHERE ticker = ? AND observed_at <= ? "
            "ORDER BY observed_at ASC LIMIT ?",
            (ticker, cutoff_iso, limit),
        )
    return [_row_to_fact(r) for r in cur.fetchall()]


def universe_as_of(store: EvidenceStore, as_of: datetime) -> list[str]:
    """Tickers that were tradeable at `as_of` — survivorship-safe, not today's list.

    A ticker is in the universe if it was registered by `as_of` and its active period
    had not yet closed (delisting, acquisition, rename) as of `as_of`.
    """
    as_of_iso = as_of.isoformat()
    cur = store.conn.execute(
        "SELECT DISTINCT ticker FROM securities_history "
        "WHERE active_from <= ? AND (active_to IS NULL OR active_to > ?) "
        "ORDER BY ticker",
        (as_of_iso, as_of_iso),
    )
    return [row["ticker"] for row in cur.fetchall()]
