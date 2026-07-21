"""Criterion 3 — Position sizing.

Framework intent: Kelly-fraction or risk-budget based sizing check. For MVP we
read ``state.metadata['target_size_pct']`` and bucket it:

- ``target_size_pct`` <= 0.05 (5%) → 1.0
- ``target_size_pct`` <= 0.10 (10%) → 0.7
- otherwise → 0.3
- if missing or non-numeric → 0.5 with rationale "no target size in state"

Implements ``finforge_core.protocols.Scorer``.
"""

from __future__ import annotations

from finforge_core.models.scoring import CriterionScore
from finforge_core.models.state import TradingStateSnapshot

CRITERION_ID = 3
CRITERION_NAME = "position_sizing"
RUBRIC_VERSION = "v1.0"

_TIGHT_THRESHOLD = 0.05
_MEDIUM_THRESHOLD = 0.10
_SCORE_TIGHT = 1.0
_SCORE_MEDIUM = 0.7
_SCORE_LOOSE = 0.3
_SCORE_UNKNOWN = 0.5
_METADATA_KEY = "target_size_pct"


class PositionSizingScorer:
    """Pure-framework scorer keyed off ``state.metadata['target_size_pct']``."""

    criterion_id = CRITERION_ID
    criterion_name = CRITERION_NAME
    rubric_version = RUBRIC_VERSION

    def score(self, state: TradingStateSnapshot) -> CriterionScore:
        raw = state.metadata.get(_METADATA_KEY)
        if not isinstance(raw, int | float) or isinstance(raw, bool):
            return CriterionScore(
                criterion_id=CRITERION_ID,
                criterion_name=CRITERION_NAME,
                score=_SCORE_UNKNOWN,
                confidence=0.3,
                evidence_fact_ids=[],
                rubric_version=RUBRIC_VERSION,
                rationale="no target size in state",
            )

        target = float(raw)
        if target <= _TIGHT_THRESHOLD:
            score = _SCORE_TIGHT
            bucket = f"<= {_TIGHT_THRESHOLD:.0%} (tight)"
        elif target <= _MEDIUM_THRESHOLD:
            score = _SCORE_MEDIUM
            bucket = f"<= {_MEDIUM_THRESHOLD:.0%} (medium)"
        else:
            score = _SCORE_LOOSE
            bucket = f"> {_MEDIUM_THRESHOLD:.0%} (loose)"

        rationale = f"target_size_pct={target:.4f} → {bucket}; score={score:.2f}."
        return CriterionScore(
            criterion_id=CRITERION_ID,
            criterion_name=CRITERION_NAME,
            score=score,
            confidence=1.0,
            evidence_fact_ids=[],
            rubric_version=RUBRIC_VERSION,
            rationale=rationale,
        )
