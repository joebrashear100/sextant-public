"""Pydantic models. Every cross-package boundary uses these types."""

from __future__ import annotations

from finforge_core.models.actions import ProposedAction, RuleCheck, WriteResult
from finforge_core.models.agents import AgentResult
from finforge_core.models.facts import (
    AnalystAction,
    Catalyst,
    EarningsEvent,
    Fact,
    Filing,
    FundamentalMetric,
    InsiderTransaction,
    NewsItem,
    Quote,
    TrialUpdate,
)
from finforge_core.models.portfolio import Lot, Position, ReEntryTrigger, Trade
from finforge_core.models.scoring import CriterionScore, CrossCheck, Recommendation, ScorecardRun
from finforge_core.models.state import TradingStateSnapshot

__all__ = [
    "AgentResult",
    "AnalystAction",
    "Catalyst",
    "CriterionScore",
    "CrossCheck",
    "EarningsEvent",
    "Fact",
    "Filing",
    "FundamentalMetric",
    "InsiderTransaction",
    "Lot",
    "NewsItem",
    "Position",
    "ProposedAction",
    "Quote",
    "ReEntryTrigger",
    "Recommendation",
    "RuleCheck",
    "ScorecardRun",
    "Trade",
    "TradingStateSnapshot",
    "TrialUpdate",
    "WriteResult",
]
