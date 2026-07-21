"""Criterion 11 — Valuation check.

Framework intent: deterministic multiple-vs-peer-median check. PE bucketing sets
the base score; PEG and EV/EBITDA, when present, now **adjust** it (previously
they were merely cited as evidence and left the score inert):

- Base from PE: PE absent or <15 -> 0.6 (cheap/unknown), 15..30 -> 0.5 (fair),
  >30 -> 0.3 (rich).
- PEG < 1.0 -> +0.1 (growth-adjusted cheap); PEG > 2.0 -> -0.1.
- EV/EBITDA < 10 -> +0.1; EV/EBITDA > 20 -> -0.1.
- Final score clamped to [0, 1].

Confidence rises with the number of valuation metrics actually present
(0.6 with one, up to 0.9 with all three) — more corroboration, more confidence.

Implements ``finforge_core.protocols.Scorer``.
"""

from __future__ import annotations

from decimal import Decimal

from finforge_core.models.facts import FundamentalMetric
from finforge_core.models.scoring import CriterionScore
from finforge_core.models.state import TradingStateSnapshot

CRITERION_ID = 11
CRITERION_NAME = "valuation_check"
RUBRIC_VERSION = "v1.1"

_PE_NAME = "PE_ratio"
_PEG_NAME = "PEG"
_EV_EBITDA_NAME = "EV_EBITDA"
_TRACKED_METRICS = frozenset({_PE_NAME, _PEG_NAME, _EV_EBITDA_NAME})
_PE_CHEAP = 15.0
_PE_RICH = 30.0
_SCORE_CHEAP_OR_UNKNOWN = 0.6
_SCORE_FAIR = 0.5
_SCORE_RICH = 0.3
_ADJUST = 0.1


class ValuationCheckScorer:
    """Deterministic scorer: PE bucket base, PEG + EV/EBITDA adjustments."""

    criterion_id = CRITERION_ID
    criterion_name = CRITERION_NAME
    rubric_version = RUBRIC_VERSION

    def score(self, state: TradingStateSnapshot) -> CriterionScore:
        evidence, values = self._collect(state)
        score, reasons = self._pe_base(values.get(_PE_NAME))
        score = self._apply_adjustment(score, reasons, "PEG", values.get(_PEG_NAME), 1.0, 2.0)
        score = self._apply_adjustment(
            score, reasons, "EV/EBITDA", values.get(_EV_EBITDA_NAME), 10.0, 20.0
        )
        score = max(0.0, min(1.0, score))
        confidence = min(0.9, 0.5 + 0.1 * len(values)) if values else 0.6

        return CriterionScore(
            criterion_id=CRITERION_ID,
            criterion_name=CRITERION_NAME,
            score=round(score, 4),
            confidence=round(confidence, 4),
            evidence_fact_ids=evidence,
            rubric_version=RUBRIC_VERSION,
            rationale="; ".join(reasons) + f"; final={score:.2f}.",
        )

    @staticmethod
    def _collect(state: TradingStateSnapshot) -> tuple[list[str], dict[str, float]]:
        evidence: list[str] = []
        values: dict[str, float] = {}
        for fact in state.facts:
            if not isinstance(fact, FundamentalMetric) or fact.metric_name not in _TRACKED_METRICS:
                continue
            evidence.append(fact.content_hash)
            coerced = ValuationCheckScorer._coerce_float(fact.metric_value)
            if coerced is not None:
                values[fact.metric_name] = coerced
        return evidence, values

    @staticmethod
    def _pe_base(pe_value: float | None) -> tuple[float, list[str]]:
        if pe_value is None:
            return _SCORE_CHEAP_OR_UNKNOWN, [
                f"no PE_ratio fact; base={_SCORE_CHEAP_OR_UNKNOWN:.2f}"
            ]
        if pe_value < _PE_CHEAP:
            return _SCORE_CHEAP_OR_UNKNOWN, [f"PE={pe_value:.2f} < {_PE_CHEAP}; base=0.60"]
        if pe_value <= _PE_RICH:
            return _SCORE_FAIR, [f"PE={pe_value:.2f} in [{_PE_CHEAP}, {_PE_RICH}]; base=0.50"]
        return _SCORE_RICH, [f"PE={pe_value:.2f} > {_PE_RICH}; base=0.30"]

    @staticmethod
    def _apply_adjustment(
        score: float, reasons: list[str], name: str, value: float | None, lo: float, hi: float
    ) -> float:
        """Cheaper than ``lo`` lifts the score; richer than ``hi`` lowers it."""
        if value is None:
            return score
        if value < lo:
            reasons.append(f"{name}={value:.2f} < {lo} (+{_ADJUST})")
            return score + _ADJUST
        if value > hi:
            reasons.append(f"{name}={value:.2f} > {hi} (-{_ADJUST})")
            return score - _ADJUST
        return score

    @staticmethod
    def _coerce_float(value: Decimal | float | int) -> float | None:
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
