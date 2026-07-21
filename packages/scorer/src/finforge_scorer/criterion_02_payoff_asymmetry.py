"""Criterion 2 — Payoff asymmetry.

Framework intent: upside / downside ratio with LLM context for qualitative
factors. For MVP this is a deterministic scorer keyed off binary catalysts.

- Count ``Catalyst`` facts where ``binary=True`` and the target date falls in
  ``(today, today + 90 days]`` (using ``confirmed_date`` if set, else
  ``expected_date``).
- 0 binary catalysts in window → 0.2
- 1 → 0.6
- 2 or more → 0.9
- Capped at 1.0 by construction.

Implements ``finforge_core.protocols.Scorer``.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from finforge_core.models.facts import Catalyst
from finforge_core.models.scoring import CriterionScore
from finforge_core.models.state import TradingStateSnapshot

CRITERION_ID = 2
CRITERION_NAME = "payoff_asymmetry"
RUBRIC_VERSION = "v1.0"

_WINDOW_DAYS = 90
_SCORE_NONE = 0.2
_SCORE_ONE = 0.6
_SCORE_MANY = 0.9


class PayoffAsymmetryScorer:
    """Deterministic scorer based on binary-catalyst density."""

    criterion_id = CRITERION_ID
    criterion_name = CRITERION_NAME
    rubric_version = RUBRIC_VERSION

    def __init__(self, *, today: datetime | None = None) -> None:
        self._today = today or datetime.now(tz=UTC)

    def score(self, state: TradingStateSnapshot) -> CriterionScore:
        evidence: list[str] = []
        binary_catalysts: list[Catalyst] = []
        for fact in state.facts:
            if isinstance(fact, Catalyst) and fact.binary and self._is_upcoming(fact):
                binary_catalysts.append(fact)
                evidence.append(fact.content_hash)

        count = len(binary_catalysts)
        if count == 0:
            score = _SCORE_NONE
        elif count == 1:
            score = _SCORE_ONE
        else:
            score = _SCORE_MANY
        score = min(1.0, score)

        rationale = (
            f"{count} upcoming binary catalyst(s) in next {_WINDOW_DAYS} days; score={score:.2f}."
        )
        return CriterionScore(
            criterion_id=CRITERION_ID,
            criterion_name=CRITERION_NAME,
            score=score,
            confidence=1.0,
            evidence_fact_ids=evidence,
            rubric_version=RUBRIC_VERSION,
            rationale=rationale,
        )

    def _is_upcoming(self, catalyst: Catalyst) -> bool:
        target = catalyst.confirmed_date or catalyst.expected_date
        if target is None:
            return False
        target_dt = datetime.combine(target, datetime.min.time(), tzinfo=UTC)
        delta = target_dt - self._today
        return timedelta(0) < delta <= timedelta(days=_WINDOW_DAYS)
