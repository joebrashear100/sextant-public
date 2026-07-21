"""Lightweight type aliases used across packages."""

from __future__ import annotations

from typing import NewType

CorrelationId = NewType("CorrelationId", str)
"""ID propagated through orchestration so logs across nodes can be joined."""

ContentHash = NewType("ContentHash", str)
"""SHA-256 of canonical fact payload — primary idempotency key for facts."""

FactId = NewType("FactId", str)
RecommendationId = NewType("RecommendationId", str)
ScorecardRunId = NewType("ScorecardRunId", str)
DebateId = NewType("DebateId", str)
AgentRunId = NewType("AgentRunId", str)
RuleCheckId = NewType("RuleCheckId", str)
OverrideId = NewType("OverrideId", str)
LotId = NewType("LotId", str)
TradeId = NewType("TradeId", str)
PositionSnapshotId = NewType("PositionSnapshotId", str)
AlertId = NewType("AlertId", str)
