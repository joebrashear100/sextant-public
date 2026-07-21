"""Walk the facts table by ``observed_at`` and re-run scoring as of each tick."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import datetime
from typing import Any

from finforge_store.db import EvidenceStore
from finforge_store.queries.temporal import facts_as_of
from pydantic import BaseModel, ConfigDict


class ReplayResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    ticker: str
    as_of: datetime
    aggregate_score: float
    criterion_scores: list[dict[str, Any]]


def iter_history(store: EvidenceStore, ticker: str) -> Iterator[ReplayResult]:
    """Yield a ReplayResult per persisted scorecard run for `ticker`.

    Useful for charting calibration over time without re-running the scorers.
    """
    rows = store.conn.execute(
        "SELECT * FROM scorecard_runs WHERE ticker = ? ORDER BY run_at",
        (ticker,),
    ).fetchall()
    for r in rows:
        crit_rows = store.conn.execute(
            "SELECT * FROM criterion_scores WHERE scorecard_run_id = ?",
            (r["scorecard_run_id"],),
        ).fetchall()
        yield ReplayResult(
            ticker=r["ticker"],
            as_of=datetime.fromisoformat(r["run_at"]),
            aggregate_score=r["aggregate_score"],
            criterion_scores=[
                {
                    "criterion_id": cr["criterion_id"],
                    "score": cr["score"],
                    "rationale": cr["rationale"],
                }
                for cr in crit_rows
            ],
        )


def replay_scoring(store: EvidenceStore, ticker: str) -> list[ReplayResult]:
    return list(iter_history(store, ticker))


def replay_facts_at(
    store: EvidenceStore,
    ticker: str,
    as_of: datetime,
) -> list[Any]:
    """Return facts for `ticker` whose observed_at <= `as_of`, oldest first.

    Building block for proper time-travel replay: hand these to the scorer to
    recompute the scorecard "as of" a specific historical moment. Thin wrapper —
    the query itself is SQL-pushed and owned by
    `finforge_store.queries.temporal.facts_as_of` (ADR-0031); kept here so existing
    call sites in this package don't need to change.
    """
    return facts_as_of(store, ticker, as_of)


def export_replay_json(store: EvidenceStore, ticker: str) -> str:
    """Serializable history for downstream calibration/visualization."""
    items = [r.model_dump(mode="json") for r in replay_scoring(store, ticker)]
    return json.dumps({"ticker": ticker, "history": items}, sort_keys=True, indent=2)
