"""Criterion 7 — Macro alignment.

Framework intent: deterministic regime overlay (VIX, yield curve, FOMC posture).
For MVP we look for ``FundamentalMetric`` facts whose ``metric_name`` starts
with ``"fred:"`` (the FRED provider naming convention):

- Any such fact present with ``metric_value > 0`` → 0.7 ("data available")
- Otherwise → 0.3

Implements ``finforge_core.protocols.Scorer``.
"""

from __future__ import annotations

from decimal import Decimal

from finforge_core.models.facts import FundamentalMetric
from finforge_core.models.scoring import CriterionScore
from finforge_core.models.state import TradingStateSnapshot

CRITERION_ID = 7
CRITERION_NAME = "macro_alignment"
RUBRIC_VERSION = "v1.0"

_PREFIX = "fred:"
_SCORE_HIT = 0.7
_SCORE_MISS = 0.3


class MacroAlignmentScorer:
    """Deterministic stub: presence of positive FRED metrics → 0.7."""

    criterion_id = CRITERION_ID
    criterion_name = CRITERION_NAME
    rubric_version = RUBRIC_VERSION

    def score(self, state: TradingStateSnapshot) -> CriterionScore:
        evidence: list[str] = []
        positive_hits: list[FundamentalMetric] = []
        for fact in state.facts:
            if (
                isinstance(fact, FundamentalMetric)
                and fact.metric_name.startswith(_PREFIX)
                and self._is_positive(fact.metric_value)
            ):
                positive_hits.append(fact)
                evidence.append(fact.content_hash)

        if positive_hits:
            score = _SCORE_HIT
            rationale = (
                f"{len(positive_hits)} FRED metric(s) with value > 0 present; "
                f"score={score:.2f} (data available)."
            )
        else:
            score = _SCORE_MISS
            rationale = f"no positive FRED metrics found; score={score:.2f}."

        return CriterionScore(
            criterion_id=CRITERION_ID,
            criterion_name=CRITERION_NAME,
            score=score,
            confidence=0.6,
            evidence_fact_ids=evidence,
            rubric_version=RUBRIC_VERSION,
            rationale=rationale,
        )

    @staticmethod
    def _is_positive(value: Decimal | float | int) -> bool:
        try:
            return float(value) > 0.0
        except (TypeError, ValueError):
            return False
