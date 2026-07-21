"""Portfolio-side records: positions, lots, trades, re-entry triggers."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from finforge_core.enums import Side


class ReEntryTrigger(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    ticker: str = Field(min_length=1, max_length=10)
    condition_type: Literal[
        "price_below",
        "price_above",
        "rsi_below",
        "rsi_above",
        "iv_percentile_above",
        "catalyst_within_days",
        "fundamental_metric",
        "cross_check_breach",
    ]
    threshold: float
    metric_name: str | None = None
    expires_at: date | None = None
    notes: str = ""


class Lot(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    lot_id: str
    ticker: str = Field(min_length=1, max_length=10)
    acquired_at: date
    shares: Decimal = Field(gt=0)
    cost_basis_per_share: Decimal = Field(gt=0)
    account_id: str
    notes: str = ""


class Trade(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    trade_id: str
    ticker: str = Field(min_length=1, max_length=10)
    side: Side
    shares: Decimal = Field(gt=0)
    price: Decimal = Field(gt=0)
    executed_at: datetime
    account_id: str
    thesis: str = ""
    invalidation: str = ""
    catalyst_link: str | None = None
    notes: str = ""


class Position(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticker: str = Field(min_length=1, max_length=10)
    name: str = ""
    thesis: str = ""
    invalidation: str = ""
    entry_date: date | None = None
    cost_basis: Decimal | None = None
    target_size_pct: float | None = Field(default=None, ge=0.0, le=1.0)
    current_size_pct: float | None = Field(default=None, ge=0.0, le=1.0)
    re_entry_triggers: list[ReEntryTrigger] = Field(default_factory=list)
    behavioral_notes: list[str] = Field(default_factory=list)
    last_review_date: date | None = None
