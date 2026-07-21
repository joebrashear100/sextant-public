"""BehavioralFlag — emitted by every detector when a pattern fires."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class BehavioralFlag(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    detector: str
    severity: Literal["advisory", "warn"] = "advisory"
    pattern_id: str = Field(description="Maps to lessons-learned L-NNN ids")
    title: str
    rationale: str
    evidence_trade_ids: list[str] = Field(default_factory=list)
    detected_at: datetime = Field(default_factory=lambda: datetime.now(tz=UTC))
