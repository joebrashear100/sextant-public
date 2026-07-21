"""Configuration + safety defaults for the automatic paper-trading loop."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class AutotradeConfig(BaseModel):
    """Knobs for one autotrade cycle. Defaults are the conservative safety values."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    enabled: bool = False  # in-config arm; ANDed with the store kill switch
    dry_run: bool = True  # default: emit synthetic orders, place nothing
    max_concurrent_binaries: int = Field(default=2, ge=1, le=2)  # hard concurrency rail
    equity_cap_pct: float = Field(default=0.25, gt=0.0, le=1.0)
    days_ahead: int = Field(default=180, ge=1)
