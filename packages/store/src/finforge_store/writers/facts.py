"""Idempotent fact writer. Content-hash is the primary key."""

from __future__ import annotations

from finforge_core.models.actions import WriteResult
from finforge_core.models.facts import (
    AnalystAction,
    Catalyst,
    EarningsEvent,
    EconomicIndicator,
    Filing,
    FundamentalMetric,
    Holding13F,
    InsiderTransaction,
    NewsItem,
    OptionsChain,
    Quote,
    Transcript,
    TrialUpdate,
    canonical_payload,
)

from finforge_store.db import EvidenceStore

_AnyFact = (
    Quote
    | Filing
    | EarningsEvent
    | TrialUpdate
    | InsiderTransaction
    | AnalystAction
    | NewsItem
    | FundamentalMetric
    | Catalyst
    | OptionsChain
    | Holding13F
    | Transcript
    | EconomicIndicator
)


def write_fact(
    store: EvidenceStore,
    fact: _AnyFact,
    correlation_id: str | None = None,
) -> WriteResult:
    """Write a single Fact. Re-writes are no-ops (idempotent on content_hash)."""
    fact_id = fact.content_hash
    cur = store.conn.execute("SELECT 1 FROM facts WHERE fact_id = ? LIMIT 1", (fact_id,))
    if cur.fetchone() is not None:
        return WriteResult(outcome="skipped_duplicate", fact_id=fact_id)
    payload = canonical_payload(fact)
    with store.transaction() as conn:
        conn.execute(
            "INSERT INTO facts (fact_id, kind, ticker, source, fetched_at, observed_at, "
            "payload_version, payload_json, correlation_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                fact_id,
                str(fact.kind),
                fact.ticker,
                fact.source,
                fact.fetched_at.isoformat(),
                fact.observed_at.isoformat(),
                fact.payload_version,
                payload,
                correlation_id,
            ),
        )
    return WriteResult(outcome="written", fact_id=fact_id)
