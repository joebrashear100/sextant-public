"""Criterion 6 — Diversification fit.

Framework intent: deterministic scorer over how well a new position fits the
existing book (concentration, correlation, sector/factor overlap). The scorer
stays **pure** — it never imports the portfolio package (which does I/O).
Instead it consumes whatever the orchestration graph has already computed:

1. If ``state.metadata["diversification_context"]`` is present, it is the
   authoritative fit (the graph computed it via the portfolio package). Shape:
   ``{"fit_score": float in [0,1], "basis": str}``. Confidence 0.6.
2. Else, if the book (``state.positions``) carries position weights, score off a
   Herfindahl concentration proxy: ``fit = 1 - HHI`` (a concentrated book leaves
   little room, a diversified one leaves more). Confidence 0.5.
3. Else, neutral 0.5 at low confidence 0.2 — honestly "no book context".

Implements ``finforge_core.protocols.Scorer``.
"""

from __future__ import annotations

from typing import Any

from finforge_core.models.scoring import CriterionScore
from finforge_core.models.state import TradingStateSnapshot

CRITERION_ID = 6
CRITERION_NAME = "diversification_fit"
RUBRIC_VERSION = "v1.1"

_NEUTRAL_SCORE = 0.5
_CONTEXT_KEY = "diversification_context"


def _coerce_fit(value: Any) -> float | None:
    try:
        fit = float(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, min(1.0, fit))


class DiversificationFitScorer:
    """Pure scorer: prefers graph-supplied context, else a positions HHI proxy."""

    criterion_id = CRITERION_ID
    criterion_name = CRITERION_NAME
    rubric_version = RUBRIC_VERSION

    def score(self, state: TradingStateSnapshot) -> CriterionScore:
        context = state.metadata.get(_CONTEXT_KEY)
        if isinstance(context, dict) and "fit_score" in context:
            fit = _coerce_fit(context["fit_score"])
            if fit is not None:
                basis = str(context.get("basis", "graph-supplied diversification context"))
                return self._result(fit, 0.6, f"diversification context: {basis} (fit={fit:.2f}).")

        weights = [p.current_size_pct for p in state.positions if p.current_size_pct is not None]
        if weights:
            hhi = sum(w * w for w in weights)
            fit = max(0.0, min(1.0, 1.0 - hhi))
            return self._result(
                fit,
                0.5,
                f"{len(weights)} sized position(s), HHI={hhi:.3f} -> fit={fit:.2f}.",
            )

        return self._result(
            _NEUTRAL_SCORE,
            0.2,
            "no diversification context and no sized positions; neutral 0.5 at low confidence.",
        )

    @staticmethod
    def _result(score: float, confidence: float, rationale: str) -> CriterionScore:
        return CriterionScore(
            criterion_id=CRITERION_ID,
            criterion_name=CRITERION_NAME,
            score=score,
            confidence=confidence,
            evidence_fact_ids=[],
            rubric_version=RUBRIC_VERSION,
            rationale=rationale,
        )
