"""Criterion 12 — Not chasing.

Framework intent: avoid buying into a parabolic move. This scorer measures the
**distance of the current price below its recent high** from the ``Quote`` facts
in state: a name well off its high is clearly not being chased; a name printing
fresh highs is. Using the trailing 30-day window (falling back to all available
quotes when the window is thin):

- distance_from_high = (recent_high - current) / recent_high
- score = min(1.0, distance_from_high / 0.20) — i.e. >=20% below the high -> 1.0
- Fewer than 2 quotes -> 0.5 at low confidence 0.2 (insufficient history; no
  free pass, unlike the old POC stub that returned 1.0 by construction).

Implements ``finforge_core.protocols.Scorer``.
"""

from __future__ import annotations

from datetime import timedelta

from finforge_core.models.facts import Quote
from finforge_core.models.scoring import CriterionScore
from finforge_core.models.state import TradingStateSnapshot

CRITERION_ID = 12
CRITERION_NAME = "not_chasing"
RUBRIC_VERSION = "v1.1"

_WINDOW_DAYS = 30
_FULL_CREDIT_DISTANCE = 0.20  # >=20% below the recent high -> not chasing


class NotChasingScorer:
    """Deterministic scorer: distance of current price below its 30-day high."""

    criterion_id = CRITERION_ID
    criterion_name = CRITERION_NAME
    rubric_version = RUBRIC_VERSION

    def score(self, state: TradingStateSnapshot) -> CriterionScore:
        quotes = sorted(
            (f for f in state.facts if isinstance(f, Quote)),
            key=lambda q: q.observed_at,
        )
        if len(quotes) < 2:
            return CriterionScore(
                criterion_id=CRITERION_ID,
                criterion_name=CRITERION_NAME,
                score=0.5,
                confidence=0.2,
                evidence_fact_ids=[],
                rubric_version=RUBRIC_VERSION,
                rationale="fewer than 2 Quote facts; insufficient price history -> neutral 0.5.",
            )

        cutoff = state.as_of - timedelta(days=_WINDOW_DAYS)
        window = [q for q in quotes if q.observed_at >= cutoff]
        if len(window) < 2:
            window = quotes  # thin window -> use all available history

        latest = quotes[-1]
        current = float(latest.price)
        high_quote = max(window, key=lambda q: q.price)
        recent_high = float(high_quote.price)

        distance = (recent_high - current) / recent_high if recent_high > 0 else 0.0
        score = max(0.0, min(1.0, distance / _FULL_CREDIT_DISTANCE))
        rationale = (
            f"current ${current:,.2f} vs {_WINDOW_DAYS}d high ${recent_high:,.2f} "
            f"({distance:.1%} below) -> {score:.2f}."
        )
        return CriterionScore(
            criterion_id=CRITERION_ID,
            criterion_name=CRITERION_NAME,
            score=round(score, 4),
            confidence=0.7,
            evidence_fact_ids=[latest.content_hash, high_quote.content_hash],
            rubric_version=RUBRIC_VERSION,
            rationale=rationale,
        )
