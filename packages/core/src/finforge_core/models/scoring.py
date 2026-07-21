"""Scoring records: cross-checks, criterion scores, scorecard runs, recommendations."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from finforge_core.enums import Recommendation as RecommendationDecision
from finforge_core.models.facts import utcnow


class CrossCheck(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    cross_check_id: str
    primary_fact_id: str
    secondary_fact_id: str
    metric_name: str
    primary_value: Decimal | float | int
    secondary_value: Decimal | float | int
    delta_pct: float
    agrees: bool
    threshold_pct: float = Field(
        description="Allowed delta_pct beyond which cross-check fails.",
        ge=0.0,
    )
    checked_at: datetime = Field(default_factory=utcnow)


class CriterionScore(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    criterion_id: int = Field(ge=1, le=12)
    criterion_name: str
    score: float = Field(ge=0.0, le=1.0)
    confidence: float = Field(ge=0.0, le=1.0)
    evidence_fact_ids: list[str] = Field(default_factory=list)
    rubric_version: str
    rationale: str


class ScorecardRun(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    scorecard_run_id: str
    ticker: str = Field(min_length=1, max_length=10)
    run_at: datetime = Field(default_factory=utcnow)
    criterion_scores: list[CriterionScore]
    aggregate_score: float = Field(ge=0.0, le=1.0)
    aggregate_method: str = Field(
        default="unweighted_mean",
        description="Versioned aggregator function name.",
    )
    correlation_id: str | None = None

    @model_validator(mode="after")
    def _check_unique_criteria(self) -> ScorecardRun:
        ids = [c.criterion_id for c in self.criterion_scores]
        if len(ids) != len(set(ids)):
            raise ValueError("ScorecardRun has duplicate criterion_ids")
        return self


class Recommendation(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    recommendation_id: str
    ticker: str = Field(min_length=1, max_length=10)
    decision: RecommendationDecision
    target_size_pct: float | None = Field(default=None, ge=0.0, le=1.0)
    rationale: str
    scorecard_run_id: str
    debate_id: str | None = None
    rule_check_ids: list[str] = Field(default_factory=list)
    invalidation: str = ""
    catalyst_link: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    expires_at: datetime | None = None
    cost_usd: Decimal | None = Field(
        default=None, description="LLM cost attributable to this recommendation."
    )
    issued_at: datetime = Field(default_factory=utcnow)
    correlation_id: str | None = None
    schema_version: Literal[1] = 1
