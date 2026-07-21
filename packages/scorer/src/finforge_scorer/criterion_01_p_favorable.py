"""Criterion 1 — P(favorable outcome).

Framework intent: an LLM-judged probability of a favorable outcome anchored to
base rates (FDA approval rates, surprise hit rates, etc.). For MVP this is a
deterministic stub:

- Baseline 0.5
- +0.2 if a recent ``AnalystAction`` exists with a ``new_rating`` containing
  "Buy" or "Outperform" (case-insensitive)
- +0.1 if any ``InsiderTransaction`` of type ``"buy"`` is present
- Capped at 1.0

Confidence is set to 0.4 to reflect that this is a stub for an LLM-judged
criterion. Real LLM wiring is deferred (see ``docs/migrated/scorecard.md``).

Implements ``finforge_core.protocols.Scorer``.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from finforge_core.models.facts import AnalystAction, InsiderTransaction
from finforge_core.models.scoring import CriterionScore
from finforge_core.models.state import TradingStateSnapshot

CRITERION_ID = 1
CRITERION_NAME = "p_favorable"
RUBRIC_VERSION = "v1.0"

_BASELINE = 0.5
_ANALYST_BOOST = 0.2
_INSIDER_BUY_BOOST = 0.1
_RECENCY_WINDOW_DAYS = 90
_STUB_CONFIDENCE = 0.4
_FAVORABLE_RATING_TOKENS = ("buy", "outperform")


class PFavorableScorer:
    """Deterministic stub for the P(favorable) criterion.

    The framework specifies an LLM-judged scorer; this class produces a
    reproducible heuristic from already-collected facts so the scorecard can
    aggregate end-to-end before the LLM client is wired in.
    """

    criterion_id = CRITERION_ID
    criterion_name = CRITERION_NAME
    rubric_version = RUBRIC_VERSION

    def __init__(self, *, today: datetime | None = None) -> None:
        self._today = today or datetime.now(tz=UTC)

    def score(self, state: TradingStateSnapshot) -> CriterionScore:
        evidence: list[str] = []
        analyst_hits: list[AnalystAction] = []
        insider_buys: list[InsiderTransaction] = []

        for fact in state.facts:
            if isinstance(fact, AnalystAction) and self._is_recent(fact.observed_at):
                rating = (fact.new_rating or "").lower()
                if any(token in rating for token in _FAVORABLE_RATING_TOKENS):
                    analyst_hits.append(fact)
                    evidence.append(fact.content_hash)
            elif (
                isinstance(fact, InsiderTransaction)
                and fact.transaction_type == "buy"
                and self._is_recent(fact.observed_at)
            ):
                insider_buys.append(fact)
                evidence.append(fact.content_hash)

        score = _BASELINE
        boosts: list[str] = []
        if analyst_hits:
            score += _ANALYST_BOOST
            boosts.append(
                f"+{_ANALYST_BOOST:.2f} for {len(analyst_hits)} favorable analyst action(s)"
            )
        if insider_buys:
            score += _INSIDER_BUY_BOOST
            boosts.append(f"+{_INSIDER_BUY_BOOST:.2f} for {len(insider_buys)} insider buy(s)")
        score = min(1.0, score)

        if boosts:
            rationale = f"baseline {_BASELINE:.2f}; " + "; ".join(boosts) + f"; final {score:.2f}."
        else:
            rationale = (
                f"baseline {_BASELINE:.2f}; no favorable analyst or insider buy facts in last "
                f"{_RECENCY_WINDOW_DAYS} days; final {score:.2f}."
            )

        return CriterionScore(
            criterion_id=CRITERION_ID,
            criterion_name=CRITERION_NAME,
            score=score,
            confidence=_STUB_CONFIDENCE,
            evidence_fact_ids=evidence,
            rubric_version=RUBRIC_VERSION,
            rationale=rationale,
        )

    def _is_recent(self, when: datetime) -> bool:
        delta = self._today - when
        return timedelta(0) <= delta <= timedelta(days=_RECENCY_WINDOW_DAYS)
