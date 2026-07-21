"""Criterion 5 — Thesis specificity.

Framework intent: an LLM-judged check that the thesis is concrete ("X happens
because Y"). For MVP the stub uses thesis length as a crude proxy for
specificity:

- score = min(1.0, len(thesis) / 200) for the longest thesis across positions
- 0.0 if there are no positions or all theses are empty

Confidence is 0.4 to mark this as a stub for an LLM-judged criterion.

Implements ``finforge_core.protocols.Scorer``.
"""

from __future__ import annotations

from finforge_core.models.scoring import CriterionScore
from finforge_core.models.state import TradingStateSnapshot

CRITERION_ID = 5
CRITERION_NAME = "thesis_specificity"
RUBRIC_VERSION = "v1.0"

_LENGTH_NORMALIZER = 200.0
_STUB_CONFIDENCE = 0.4


class ThesisSpecificityScorer:
    """Stub scorer: thesis length as a proxy for specificity."""

    criterion_id = CRITERION_ID
    criterion_name = CRITERION_NAME
    rubric_version = RUBRIC_VERSION

    def score(self, state: TradingStateSnapshot) -> CriterionScore:
        if not state.positions:
            return CriterionScore(
                criterion_id=CRITERION_ID,
                criterion_name=CRITERION_NAME,
                score=0.0,
                confidence=_STUB_CONFIDENCE,
                evidence_fact_ids=[],
                rubric_version=RUBRIC_VERSION,
                rationale="no positions in state; score=0.0.",
            )

        longest_len = max(len(p.thesis) for p in state.positions)
        score = min(1.0, longest_len / _LENGTH_NORMALIZER)
        rationale = (
            f"longest thesis across {len(state.positions)} position(s) is "
            f"{longest_len} chars; normalized to {score:.2f}."
        )
        return CriterionScore(
            criterion_id=CRITERION_ID,
            criterion_name=CRITERION_NAME,
            score=score,
            confidence=_STUB_CONFIDENCE,
            evidence_fact_ids=[],
            rubric_version=RUBRIC_VERSION,
            rationale=rationale,
        )
