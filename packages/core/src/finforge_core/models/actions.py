"""Action / rule check records and write-result types."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from finforge_core.enums import RuleSeverity, Side
from finforge_core.models.facts import utcnow


class ProposedAction(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    ticker: str = Field(min_length=1, max_length=10)
    side: Side
    shares: Decimal | None = Field(default=None, gt=0)
    target_size_pct: float | None = Field(default=None, ge=0.0, le=1.0)
    proposed_at: datetime = Field(default_factory=utcnow)
    rationale: str = ""


class RuleCheck(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    rule_check_id: str
    rule_id: str = Field(pattern=r"^R-\d{3,4}$")
    rule_name: str
    severity: RuleSeverity
    passed: bool
    rationale: str
    overridden: bool = False
    override_id: str | None = None
    checked_at: datetime = Field(default_factory=utcnow)


class WriteResult(BaseModel):
    """Result envelope for store writers — success, idempotent skip, or failure."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    outcome: Literal["written", "skipped_duplicate", "failed"]
    fact_id: str | None = None
    error: str | None = None
