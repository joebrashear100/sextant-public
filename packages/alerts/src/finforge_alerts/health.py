"""Channel health check — pinger for failover decisions.

Phase 4 P4-B: every 5 min, ping primary; failover to secondary if 3 consecutive
failures. POC scope here is the type contract + a deterministic in-process
counter; the actual cron is GitHub Actions or Prefect.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


class HealthStatus(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    channel: str
    status: Literal["healthy", "degraded", "down"]
    consecutive_failures: int
    last_check: datetime


class HealthMonitor:
    """In-process pinger state machine. Tests inject the probe."""

    failover_threshold = 3

    def __init__(self) -> None:
        self._fail_counts: dict[str, int] = {}
        self._last_check: dict[str, datetime] = {}

    def record_probe(self, channel: str, ok: bool) -> HealthStatus:
        status: Literal["healthy", "degraded", "down"]
        if ok:
            self._fail_counts[channel] = 0
            status = "healthy"
        else:
            self._fail_counts[channel] = self._fail_counts.get(channel, 0) + 1
            status = "down" if self._fail_counts[channel] >= self.failover_threshold else "degraded"
        when = datetime.now(tz=UTC)
        self._last_check[channel] = when
        return HealthStatus(
            channel=channel,
            status=status,
            consecutive_failures=self._fail_counts[channel],
            last_check=when,
        )

    def should_failover(self, channel: str) -> bool:
        return self._fail_counts.get(channel, 0) >= self.failover_threshold
