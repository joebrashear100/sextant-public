"""Bridge the mechanical strategy lab into the typed store (Phase 2).

``scripts/strategy_lab.py`` paper-trades a handful of high-frequency rule-based
strategies into a self-contained ``data/lab/ledger.jsonl`` - fully disconnected
from the typed store. That is the fastest source of *graded outcomes* the system
has (many trades per week vs 1-3 catalyst trades per month), and the structure
meta-learner is starved without it. This module syncs closed ledger trades into
``order_outcomes`` so ``recalibrate_structure_edge`` learns from them too, cutting
time-to-significance dramatically.

Each lab strategy becomes one *mechanical* hypothesis (``route=mechanical_lab``,
features ``mechanical`` / ``strategy:<name>`` / ``edge:technical_reversion``) - so
the learner earns both a per-strategy edge and a pooled "do mechanical structures
pay" signal. Each closed ledger trade becomes a synthetic, terminal
``order_outcomes`` row linked to that hypothesis and graded by realized-PnL sign.

Two deliberate separations keep the binary framework clean:

- lab outcomes carry ``predicted_p=None`` / ``catalyst_type=None``, so they are
  excluded from the catalyst-type priors (``recalibrate_priors`` filters non-null
  catalyst types) and from the probabilistic calibration report (which considers
  only ``predicted_p``-bearing rows); their edge lives in ``view structure-edge``.
- rows are written ``closed`` + resolved (terminal), so the broker reconciler never
  touches them.

Idempotent: order ids are derived from the ledger trade id, and every writer is
insert-or-replace, so re-ingesting the same ledger never double-counts.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from finforge_core.logging import get_logger
from finforge_store.db import EvidenceStore
from finforge_store.writers.hypotheses import upsert_hypothesis
from finforge_store.writers.orders import write_order
from finforge_store.writers.outcomes import (
    record_prediction,
    set_catalyst_resolution,
    set_outcome_status,
)
from pydantic import BaseModel, ConfigDict

logger = get_logger("orchestration.lab_ingestion")

_MECHANICAL_EDGE = "technical_reversion"
_DEFAULT_NOTIONAL = 1000


class LabIngestReport(BaseModel):
    """Result of one lab-ledger ingestion pass."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_at: str
    strategies: list[str] = []
    ingested: int = 0
    skipped_open: int = 0


def _hypothesis_id_for(strategy: str) -> str:
    """Stable per-strategy hypothesis id (distinct structures, not a shared hash)."""
    return f"lab-{strategy}"


def _ensure_strategy_hypothesis(store: EvidenceStore, strategy: str, *, now_iso: str) -> str:
    """Upsert the mechanical hypothesis for a lab strategy; return its id."""
    hid = _hypothesis_id_for(strategy)
    upsert_hypothesis(
        store,
        hypothesis_id=hid,
        name=f"lab: {strategy}",
        thesis=f"Mechanical rule-based probe '{strategy}' from the strategy lab.",
        edge_source=_MECHANICAL_EDGE,
        catalyst_gated=False,
        origin="seed",
        generation=0,
        parent_id=None,
        structure_features=["mechanical", f"strategy:{strategy}", f"edge:{_MECHANICAL_EDGE}"],
        route="mechanical_lab",
        created_at=now_iso,
    )
    return hid


def _ingest_trade(store: EvidenceStore, row: dict[str, Any], hid: str, *, now_iso: str) -> bool:
    """Persist one closed ledger trade as a terminal, linked order_outcome. Idempotent.

    Returns False (skipped) when the row lacks the fields to grade it.
    """
    trade_id = row.get("id")
    symbol = row.get("symbol")
    pnl_pct = row.get("pnl_pct")
    if trade_id is None or symbol is None or pnl_pct is None:
        return False
    order_id = f"lab-{trade_id}"
    entry_at = str(row.get("entry_date") or now_iso)
    notional = int(row.get("notional") or _DEFAULT_NOTIONAL)

    write_order(
        store,
        order_id=order_id,
        client_order_id=order_id,
        broker_order_id=order_id,
        ticker=str(symbol),
        side="buy",
        notional_usd=notional,
        status="lab",
        submitted_at=entry_at,
    )
    record_prediction(
        store,
        order_id=order_id,
        ticker=str(symbol),
        asym_run_id=None,
        predicted_p=None,  # mechanical: no probabilistic prediction (kept out of Brier)
        upside_to_target_pct=None,
        downside_to_floor_pct=None,
        predicted_ev_pct=None,
        total_points=None,
        catalyst_type=None,  # kept out of the catalyst-type priors
        catalyst_expected_date=None,
        criteria=[],
        hypothesis_id=hid,
    )
    resolution = "favorable" if float(pnl_pct) > 0 else "unfavorable"
    set_catalyst_resolution(store, order_id=order_id, resolution=resolution, reconciled_at=now_iso)
    # Terminal + resolved so the broker reconciler never re-touches a lab row.
    set_outcome_status(store, order_id=order_id, status="closed", reconciled_at=now_iso)
    return True


def ingest_lab_ledger(
    store: EvidenceStore, ledger_rows: list[dict[str, Any]], *, now: datetime
) -> LabIngestReport:
    """Sync closed strategy-lab trades into the store for structure-edge learning.

    ``ledger_rows`` is the parsed ``ledger.jsonl`` (list of dicts). Only ``closed``
    trades are ingested; ``open`` ones are counted and skipped. Idempotent.
    """
    now_iso = now.isoformat()
    strategies: dict[str, str] = {}
    ingested = 0
    skipped_open = 0
    for row in ledger_rows:
        if row.get("status") != "closed":
            skipped_open += 1
            continue
        strategy = str(row.get("strategy") or "unknown")
        hid = strategies.get(strategy)
        if hid is None:
            hid = _ensure_strategy_hypothesis(store, strategy, now_iso=now_iso)
            strategies[strategy] = hid
        if _ingest_trade(store, row, hid, now_iso=now_iso):
            ingested += 1

    logger.info(
        "lab_ledger_ingested",
        strategies=len(strategies),
        ingested=ingested,
        skipped_open=skipped_open,
    )
    return LabIngestReport(
        run_at=now_iso,
        strategies=sorted(strategies),
        ingested=ingested,
        skipped_open=skipped_open,
    )
