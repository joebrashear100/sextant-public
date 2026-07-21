"""TradingStateSnapshot — the value passed through the orchestration graph."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from finforge_core.models.facts import Fact, utcnow
from finforge_core.models.portfolio import Position


class TradingStateSnapshot(BaseModel):
    """Snapshot of the world a node sees when it runs.

    LangGraph nodes mutate the graph's state, but each node receives a frozen
    snapshot of the world built from the evidence store + portfolio store at
    the moment the node starts.
    """

    model_config = ConfigDict(extra="forbid")

    snapshot_id: str
    ticker: str
    as_of: datetime = Field(default_factory=utcnow)
    facts: list[Fact] = Field(default_factory=list)
    positions: list[Position] = Field(default_factory=list)
    correlation_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
