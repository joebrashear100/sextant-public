"""Read queries against the facts table."""

from __future__ import annotations

import json
from typing import Any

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
)

from finforge_store.db import EvidenceStore

_FactType = (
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

_KIND_MAP: dict[str, type[_FactType]] = {
    "quote": Quote,
    "filing": Filing,
    "earnings_event": EarningsEvent,
    "trial_update": TrialUpdate,
    "insider_transaction": InsiderTransaction,
    "analyst_action": AnalystAction,
    "options_chain": OptionsChain,
    "holding_13f": Holding13F,
    "transcript": Transcript,
    "economic_indicator": EconomicIndicator,
    "news_item": NewsItem,
    "fundamental_metric": FundamentalMetric,
    "catalyst": Catalyst,
}


def _row_to_fact(row: Any) -> _FactType:
    payload = json.loads(row["payload_json"])
    cls = _KIND_MAP[row["kind"]]
    return cls.model_validate(payload)


def get_fact(store: EvidenceStore, fact_id: str) -> _FactType | None:
    cur = store.conn.execute("SELECT * FROM facts WHERE fact_id = ?", (fact_id,))
    row = cur.fetchone()
    return _row_to_fact(row) if row else None


def find_facts_by_ticker(
    store: EvidenceStore,
    ticker: str,
    *,
    kind: str | None = None,
    limit: int = 100,
) -> list[_FactType]:
    if kind:
        cur = store.conn.execute(
            "SELECT * FROM facts WHERE ticker = ? AND kind = ? ORDER BY observed_at DESC LIMIT ?",
            (ticker, kind, limit),
        )
    else:
        cur = store.conn.execute(
            "SELECT * FROM facts WHERE ticker = ? ORDER BY observed_at DESC LIMIT ?",
            (ticker, limit),
        )
    return [_row_to_fact(r) for r in cur.fetchall()]


def list_recent_facts(store: EvidenceStore, limit: int = 50) -> list[_FactType]:
    cur = store.conn.execute(
        "SELECT * FROM facts ORDER BY fetched_at DESC LIMIT ?",
        (limit,),
    )
    return [_row_to_fact(r) for r in cur.fetchall()]


def facts_by_kind(store: EvidenceStore, kind: str, *, limit: int = 5000) -> list[_FactType]:
    """All facts of one kind, most recently fetched first. Used by audit.py's
    structural checks, which need to scan a whole kind rather than one ticker."""
    cur = store.conn.execute(
        "SELECT * FROM facts WHERE kind = ? ORDER BY fetched_at DESC LIMIT ?",
        (kind, limit),
    )
    return [_row_to_fact(r) for r in cur.fetchall()]
