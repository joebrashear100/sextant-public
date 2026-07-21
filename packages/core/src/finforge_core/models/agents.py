"""Agent run record envelope."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from finforge_core.models.facts import utcnow


class AgentResult(BaseModel):
    """Typed envelope for any LangGraph node output."""

    model_config = ConfigDict(extra="forbid")

    agent_run_id: str
    agent_name: str
    ticker: str | None = None
    output: dict[str, Any] = Field(
        default_factory=dict,
        description="Agent-specific structured output. Sub-keys typed per agent.",
    )
    evidence_fact_ids: list[str] = Field(default_factory=list)
    prompt_version: str | None = None
    model_name: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: Decimal | None = None
    latency_ms: int = Field(ge=0, default=0)
    correlation_id: str | None = None
    started_at: datetime = Field(default_factory=utcnow)
    finished_at: datetime = Field(default_factory=utcnow)
