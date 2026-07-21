"""TradingState used inside the orchestration graph.

Distinct from `core.TradingStateSnapshot` — that is the immutable per-node
input. ``OrchestrationState`` is the mutable graph-level state passed between
nodes.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from finforge_core.models.facts import Fact
from finforge_core.models.scoring import CriterionScore, Recommendation, ScorecardRun
from finforge_scorer.asymmetric import AsymmetricScorecard
from pydantic import BaseModel, ConfigDict, Field


class OrchestrationState(BaseModel):
    """Mutable state threaded through orchestration nodes."""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    correlation_id: str
    ticker: str
    started_at: datetime = Field(default_factory=lambda: datetime.now(tz=UTC))
    facts: list[Fact] = Field(default_factory=list)
    criterion_scores: list[CriterionScore] = Field(default_factory=list)
    scorecard_run: ScorecardRun | None = None
    asymmetric_scorecard: AsymmetricScorecard | None = None
    fundamentals_output: dict[str, Any] | None = None
    fundamentals_run_id: str | None = None
    recommendation: Recommendation | None = None
    fact_ids_by_source: dict[str, list[str]] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)
