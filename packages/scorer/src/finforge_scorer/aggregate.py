"""Aggregate criterion scores into a ScorecardRun.

The aggregator is **confidence-weighted** by default: a criterion that scored
high but flagged low confidence pulls the aggregate less than a high-confidence
one. This is the honest behaviour the framework wants — the legacy unweighted
mean threw confidence away, so a constant-returning stub at confidence 0.2
counted exactly as much as a fully-evidenced criterion. The unweighted mean is
retained behind an explicit ``method`` for the legacy ``discover --rubric
legacy`` path and back-compat.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime

from finforge_core.models.scoring import CriterionScore, ScorecardRun
from finforge_core.models.state import TradingStateSnapshot
from finforge_core.protocols import Scorer

from finforge_scorer.criterion_01_p_favorable import PFavorableScorer
from finforge_scorer.criterion_02_payoff_asymmetry import PayoffAsymmetryScorer
from finforge_scorer.criterion_03_position_sizing import PositionSizingScorer
from finforge_scorer.criterion_04_invalidation_clarity import InvalidationClarityScorer
from finforge_scorer.criterion_05_thesis_specificity import ThesisSpecificityScorer
from finforge_scorer.criterion_06_diversification_fit import DiversificationFitScorer
from finforge_scorer.criterion_07_macro_alignment import MacroAlignmentScorer
from finforge_scorer.criterion_08_catalyst_rich import CatalystRichScorer
from finforge_scorer.criterion_09_liquidity import LiquidityScorer
from finforge_scorer.criterion_10_management_quality import ManagementQualityScorer
from finforge_scorer.criterion_11_valuation_check import ValuationCheckScorer
from finforge_scorer.criterion_12_not_chasing import NotChasingScorer

AGGREGATE_VERSION = "confidence_weighted_v1"
LEGACY_MEAN_VERSION = "unweighted_mean_v1"


def aggregate_scorecard(
    *,
    ticker: str,
    criterion_scores: Sequence[CriterionScore],
    correlation_id: str | None = None,
    method: str = AGGREGATE_VERSION,
) -> ScorecardRun:
    """Aggregate criterion scores into a ScorecardRun.

    ``method``:
      - ``confidence_weighted_v1`` (default) — ``sum(score*confidence)/sum(confidence)``.
        When every confidence is zero the weighting is undefined, so it falls back
        to the unweighted mean and records ``unweighted_mean_v1`` as the method so
        the run states honestly how it was computed.
      - ``unweighted_mean_v1`` — the legacy mean of ``score`` (back-compat).
    """
    if not criterion_scores:
        raise ValueError("Cannot aggregate empty criterion list")

    if method == LEGACY_MEAN_VERSION:
        aggregate = sum(c.score for c in criterion_scores) / len(criterion_scores)
        used_method = LEGACY_MEAN_VERSION
    else:
        total_confidence = sum(c.confidence for c in criterion_scores)
        if total_confidence <= 0.0:
            aggregate = sum(c.score for c in criterion_scores) / len(criterion_scores)
            used_method = LEGACY_MEAN_VERSION  # honest record of the fallback
        else:
            aggregate = sum(c.score * c.confidence for c in criterion_scores) / total_confidence
            used_method = AGGREGATE_VERSION

    return ScorecardRun(
        scorecard_run_id=str(uuid.uuid4()),
        ticker=ticker,
        criterion_scores=list(criterion_scores),
        aggregate_score=round(aggregate, 6),
        aggregate_method=used_method,
        correlation_id=correlation_id,
    )


def default_scorers(*, today: datetime | None = None) -> list[Scorer]:
    """Construct one instance of each MVP scorer with default rubrics.

    Scorers that accept a ``today`` parameter receive it; others ignore it.
    The list is ordered by ``criterion_id`` 1..12.
    """
    return [
        PFavorableScorer(today=today),
        PayoffAsymmetryScorer(today=today),
        PositionSizingScorer(),
        InvalidationClarityScorer(),
        ThesisSpecificityScorer(),
        DiversificationFitScorer(),
        MacroAlignmentScorer(),
        CatalystRichScorer(today=today),
        LiquidityScorer(),
        ManagementQualityScorer(today=today),
        ValuationCheckScorer(),
        NotChasingScorer(),
    ]


def aggregate_full_scorecard(
    ticker: str,
    state: TradingStateSnapshot,
    *,
    today: datetime | None = None,
) -> ScorecardRun:
    """Run all 12 default scorers against ``state`` and aggregate.

    DEPRECATED as the decision basis. The canonical rubric is the v2.0
    Asymmetric Trade Scorecard (``finforge_scorer.asymmetric.score_asymmetric``,
    ADR-0007 / FF-0141); the MVP graph now derives its ``Recommendation`` from
    that. This legacy 12-criterion run is still produced for ``trace``/views/
    ``replay`` back-compat and for ``discover --rubric legacy``. Several of the
    underlying ``criterion_NN_*`` scorers remain low-confidence placeholders.
    Each scorer is constructed with default rubrics; ``today`` is threaded
    through to those that accept it so the run is reproducible.
    """
    scorers = default_scorers(today=today)
    criterion_scores = [s.score(state) for s in scorers]
    return aggregate_scorecard(
        ticker=ticker,
        criterion_scores=criterion_scores,
        correlation_id=state.correlation_id,
    )
