"""Criterion 9 — Liquidity.

Framework intent: deterministic check that a position can actually be entered and
exited. The v2.0 rubric's operational filter is **average dollar volume >= $5M**,
so this scorer uses the most recent ``Quote`` fact's ``price * volume`` rather
than raw share volume (a $1 stock at 1M shares is far less liquid than a $200
stock at 1M shares):

- score = min(1.0, price*volume / $5M) — i.e. $5M ADV-equivalent -> 1.0
- If no quote with a numeric volume is found -> 0.0

Implements ``finforge_core.protocols.Scorer``.
"""

from __future__ import annotations

from finforge_core.models.facts import Quote
from finforge_core.models.scoring import CriterionScore
from finforge_core.models.state import TradingStateSnapshot

CRITERION_ID = 9
CRITERION_NAME = "liquidity"
RUBRIC_VERSION = "v1.1"

_DOLLAR_VOLUME_NORMALIZER = 5_000_000.0  # v2.0 Stage-4 ADV >= $5M


class LiquidityScorer:
    """Deterministic scorer keyed off the most recent Quote's dollar volume."""

    criterion_id = CRITERION_ID
    criterion_name = CRITERION_NAME
    rubric_version = RUBRIC_VERSION

    def score(self, state: TradingStateSnapshot) -> CriterionScore:
        latest: Quote | None = None
        for fact in state.facts:
            if (
                isinstance(fact, Quote)
                and fact.volume is not None
                and (latest is None or fact.observed_at > latest.observed_at)
            ):
                latest = fact

        if latest is None or latest.volume is None:
            return CriterionScore(
                criterion_id=CRITERION_ID,
                criterion_name=CRITERION_NAME,
                score=0.0,
                confidence=1.0,
                evidence_fact_ids=[],
                rubric_version=RUBRIC_VERSION,
                rationale="no Quote fact with a numeric volume found; score=0.0.",
            )

        dollar_volume = float(latest.price) * latest.volume
        score = min(1.0, dollar_volume / _DOLLAR_VOLUME_NORMALIZER)
        rationale = (
            f"latest Quote ${float(latest.price):,.2f} x {latest.volume:,} = "
            f"${dollar_volume:,.0f} ADV; normalized vs ${int(_DOLLAR_VOLUME_NORMALIZER):,} "
            f"-> {score:.4f}."
        )
        return CriterionScore(
            criterion_id=CRITERION_ID,
            criterion_name=CRITERION_NAME,
            score=score,
            confidence=1.0,
            evidence_fact_ids=[latest.content_hash],
            rubric_version=RUBRIC_VERSION,
            rationale=rationale,
        )
