"""Criterion 4 — Invalidation clarity.

Framework intent: an LLM-judged check that the thesis is falsifiable. For MVP
the deterministic stub asks a single question: does *any* ``Position`` in
``state.positions`` carry a non-empty ``invalidation`` string?

- Any non-empty invalidation → 1.0
- Otherwise → 0.0

Confidence is 0.5 to mark this as a stub for an LLM-judged criterion.

Implements ``finforge_core.protocols.Scorer``.
"""

from __future__ import annotations

from finforge_core.models.scoring import CriterionScore
from finforge_core.models.state import TradingStateSnapshot

CRITERION_ID = 4
CRITERION_NAME = "invalidation_clarity"
RUBRIC_VERSION = "v1.0"

_STUB_CONFIDENCE = 0.5


class InvalidationClarityScorer:
    """Stub scorer: 1.0 if any position has a written invalidation."""

    criterion_id = CRITERION_ID
    criterion_name = CRITERION_NAME
    rubric_version = RUBRIC_VERSION

    def score(self, state: TradingStateSnapshot) -> CriterionScore:
        positions_with_invalidation = [p for p in state.positions if p.invalidation.strip()]
        if positions_with_invalidation:
            score = 1.0
            rationale = (
                f"{len(positions_with_invalidation)} position(s) carry a written "
                f"invalidation; score=1.0."
            )
        else:
            score = 0.0
            rationale = (
                f"{len(state.positions)} position(s) reviewed; none carry a written "
                f"invalidation; score=0.0."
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
