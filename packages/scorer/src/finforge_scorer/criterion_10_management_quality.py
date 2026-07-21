"""Criterion 10 — Management quality.

Framework intent: an LLM-judged read on insider buying/selling patterns,
capital allocation history, and transparency. For MVP we approximate with the
net of insider buys vs sells in the last 90 days:

- count(buy) - count(sell) > 0 → 0.7
- == 0 → 0.5
- < 0 → 0.3

Confidence is 0.4 to mark this as a stub for an LLM-judged criterion.

Implements ``finforge_core.protocols.Scorer``.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from finforge_core.models.facts import InsiderTransaction
from finforge_core.models.scoring import CriterionScore
from finforge_core.models.state import TradingStateSnapshot

CRITERION_ID = 10
CRITERION_NAME = "management_quality"
RUBRIC_VERSION = "v1.0"

_WINDOW_DAYS = 90
_SCORE_POSITIVE = 0.7
_SCORE_FLAT = 0.5
_SCORE_NEGATIVE = 0.3
_STUB_CONFIDENCE = 0.4


class ManagementQualityScorer:
    """Stub scorer: net insider buys vs sells over the last 90 days."""

    criterion_id = CRITERION_ID
    criterion_name = CRITERION_NAME
    rubric_version = RUBRIC_VERSION

    def __init__(self, *, today: datetime | None = None) -> None:
        self._today = today or datetime.now(tz=UTC)

    def score(self, state: TradingStateSnapshot) -> CriterionScore:
        evidence: list[str] = []
        buys = 0
        sells = 0
        for fact in state.facts:
            if not isinstance(fact, InsiderTransaction):
                continue
            if not self._is_recent(fact.observed_at):
                continue
            if fact.transaction_type == "buy":
                buys += 1
                evidence.append(fact.content_hash)
            elif fact.transaction_type == "sell":
                sells += 1
                evidence.append(fact.content_hash)

        net = buys - sells
        if net > 0:
            score = _SCORE_POSITIVE
            posture = "net buying"
        elif net == 0:
            score = _SCORE_FLAT
            posture = "balanced"
        else:
            score = _SCORE_NEGATIVE
            posture = "net selling"

        rationale = (
            f"{buys} insider buy(s), {sells} insider sell(s) in last "
            f"{_WINDOW_DAYS} days (net={net}, {posture}); score={score:.2f}."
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
        return timedelta(0) <= delta <= timedelta(days=_WINDOW_DAYS)
