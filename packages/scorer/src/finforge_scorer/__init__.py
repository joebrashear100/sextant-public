"""finforge scorer — 12 criteria, one file per criterion."""

from finforge_scorer.aggregate import (
    AGGREGATE_VERSION,
    aggregate_full_scorecard,
    aggregate_scorecard,
    default_scorers,
)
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

__all__ = [
    "AGGREGATE_VERSION",
    "CatalystRichScorer",
    "DiversificationFitScorer",
    "InvalidationClarityScorer",
    "LiquidityScorer",
    "MacroAlignmentScorer",
    "ManagementQualityScorer",
    "NotChasingScorer",
    "PFavorableScorer",
    "PayoffAsymmetryScorer",
    "PositionSizingScorer",
    "ThesisSpecificityScorer",
    "ValuationCheckScorer",
    "aggregate_full_scorecard",
    "aggregate_scorecard",
    "default_scorers",
]
