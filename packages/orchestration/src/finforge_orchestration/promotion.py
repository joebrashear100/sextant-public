"""Real-money promotion — the quadruple-gated last mile (Phase 7).

The 4-year machine's payoff is a shelf of FDR-confirmed structures. Promoting one to
real money is the single most consequential action in the system, so it is gated four
independent ways; ``promote_to_live`` records a promotion ONLY when all four hold:

1. **FDR-confirmed** - the structure has at least one feature whose edge survived the
   Benjamini-Hochberg correction (ADR-0025). A merely-learned posterior is not enough.
2. **Monte-Carlo go-live gate passed** - EV>0 and ruin<=5% under the P-haircut stress
   (the same gate autopilot computes).
3. **Kill switch armed** - a human has deliberately armed trading
   (`finforge autotrade --enable`).
4. **Typed confirmation phrase** - the operator typed the exact
   :data:`REQUIRED_CONFIRM_PHRASE`, an intentional friction against fat-fingering.

Recording a promotion is still NOT sufficient to place a real order: the live broker
(``brokers.live``) additionally requires ``FINFORGE_LIVE_MONEY=1`` AND an armed kill
switch at construction time, so the promotion ledger is one of several independent
locks, never a sole authority. Paper trading never consults any of this.
"""

from __future__ import annotations

import json
from datetime import datetime

from finforge_core.logging import get_logger
from finforge_store.db import EvidenceStore
from finforge_store.queries.hypotheses import all_hypotheses, confirmed_features
from finforge_store.queries.orders import get_autotrade_enabled, get_mc_gate_passed
from finforge_store.writers.promotions import record_promotion
from pydantic import BaseModel, ConfigDict

logger = get_logger("orchestration.promotion")

REQUIRED_CONFIRM_PHRASE = "I ACCEPT REAL MONEY RISK"
_LIVE_TIER = "live_money"


class PromotionBlockedError(RuntimeError):
    """Promotion refused because one or more gates did not hold (lists which)."""


class PromotionResult(BaseModel):
    """A recorded real-money promotion."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    hypothesis_id: str
    tier: str
    armed_by: str
    armed_at: str


def _hypothesis_features(store: EvidenceStore, hypothesis_id: str) -> set[str] | None:
    """The structure features of a persisted hypothesis, or None if it doesn't exist."""
    for row in all_hypotheses(store):
        if str(row["hypothesis_id"]) == hypothesis_id:
            try:
                return set(json.loads(str(row["structure_features"])))
            except (TypeError, json.JSONDecodeError):
                return set()
    return None


def failed_gates(store: EvidenceStore, *, hypothesis_id: str, confirm_phrase: str) -> list[str]:
    """Return the names of any unmet promotion gates (empty list == all four pass)."""
    failed: list[str] = []
    features = _hypothesis_features(store, hypothesis_id)
    if features is None:
        return ["unknown_hypothesis"]
    if not (features & confirmed_features(store)):
        failed.append("fdr_confirmed")
    if not get_mc_gate_passed(store):
        failed.append("mc_gate")
    if not get_autotrade_enabled(store):
        failed.append("kill_switch")
    if confirm_phrase != REQUIRED_CONFIRM_PHRASE:
        failed.append("confirm_phrase")
    return failed


def promote_to_live(
    store: EvidenceStore,
    *,
    hypothesis_id: str,
    confirm_phrase: str,
    armed_by: str,
    now: datetime,
) -> PromotionResult:
    """Record a real-money promotion iff all four gates hold; else raise.

    Recording a promotion does not itself place any order - it is one of the locks
    the live broker checks. Idempotent on hypothesis_id.
    """
    failed = failed_gates(store, hypothesis_id=hypothesis_id, confirm_phrase=confirm_phrase)
    if failed:
        logger.warning("promotion_blocked", hypothesis_id=hypothesis_id, failed=failed)
        raise PromotionBlockedError(f"promotion refused; unmet gates: {', '.join(failed)}")
    armed_at = now.isoformat()
    record_promotion(
        store, hypothesis_id=hypothesis_id, tier=_LIVE_TIER, armed_by=armed_by, armed_at=armed_at
    )
    logger.warning(  # deliberately loud: a real-money promotion is a P0-worthy event
        "promotion_recorded", hypothesis_id=hypothesis_id, armed_by=armed_by
    )
    return PromotionResult(
        hypothesis_id=hypothesis_id, tier=_LIVE_TIER, armed_by=armed_by, armed_at=armed_at
    )
