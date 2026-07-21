"""Fact taxonomy — every external observation lands here as a typed Fact subtype."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from finforge_core.enums import CatalystType, FactKind


class _FactBase(BaseModel):
    """Common fact envelope. Every concrete fact type extends this."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    kind: FactKind
    ticker: str = Field(min_length=1, max_length=10)
    source: str = Field(description="Provider name + endpoint, e.g. 'finnhub:quote'")
    fetched_at: datetime
    observed_at: datetime = Field(
        description="Timestamp the fact is *about* (e.g. trade time), not when fetched."
    )
    payload_version: int = Field(default=1, ge=1)

    @property
    def content_hash(self) -> str:
        """SHA-256 of canonical payload — idempotency key in the store.

        Excludes ``fetched_at`` so re-fetching the same upstream record
        produces an identical hash and the store treats it as a duplicate.
        """
        payload = self.model_dump(mode="json", exclude={"fetched_at"})
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class Quote(_FactBase):
    kind: Literal[FactKind.QUOTE] = FactKind.QUOTE
    price: Decimal
    currency: str = Field(default="USD", min_length=3, max_length=3)
    bid: Decimal | None = None
    ask: Decimal | None = None
    volume: int | None = Field(default=None, ge=0)


class Filing(_FactBase):
    kind: Literal[FactKind.FILING] = FactKind.FILING
    form_type: str = Field(description="e.g. '10-K', '10-Q', '8-K'")
    accession_number: str
    filed_at: datetime
    item_codes: list[str] = Field(default_factory=list, description="e.g. ['Item 2.02']")
    summary: str | None = None
    url: str | None = None


class EarningsEvent(_FactBase):
    kind: Literal[FactKind.EARNINGS_EVENT] = FactKind.EARNINGS_EVENT
    period: str = Field(description="e.g. 'Q4 2025'")
    eps_actual: Decimal | None = None
    eps_estimate: Decimal | None = None
    revenue_actual: Decimal | None = None
    revenue_estimate: Decimal | None = None
    surprise_pct: float | None = None


class TrialUpdate(_FactBase):
    kind: Literal[FactKind.TRIAL_UPDATE] = FactKind.TRIAL_UPDATE
    nct_id: str = Field(pattern=r"^NCT\d{8}$")
    indication: str
    phase: Literal["Phase 1", "Phase 2", "Phase 3", "Phase 4", "N/A"]
    status: str
    primary_endpoint_met: bool | None = None
    update_summary: str | None = None


class InsiderTransaction(_FactBase):
    kind: Literal[FactKind.INSIDER_TRANSACTION] = FactKind.INSIDER_TRANSACTION
    insider_name: str
    insider_title: str | None = None
    transaction_type: Literal["buy", "sell", "grant", "exercise"]
    shares: int = Field(ge=0)
    price_per_share: Decimal | None = None
    transaction_date: date


class AnalystAction(_FactBase):
    kind: Literal[FactKind.ANALYST_ACTION] = FactKind.ANALYST_ACTION
    firm: str
    analyst_name: str | None = None
    action: Literal["initiate", "upgrade", "downgrade", "reiterate", "discontinue"]
    new_rating: str | None = None
    old_rating: str | None = None
    new_price_target: Decimal | None = None
    old_price_target: Decimal | None = None


class NewsItem(_FactBase):
    kind: Literal[FactKind.NEWS_ITEM] = FactKind.NEWS_ITEM
    headline: str
    body: str | None = None
    url: str | None = None
    publisher: str
    sentiment: float | None = Field(default=None, ge=-1.0, le=1.0)


class FundamentalMetric(_FactBase):
    kind: Literal[FactKind.FUNDAMENTAL_METRIC] = FactKind.FUNDAMENTAL_METRIC
    metric_name: str
    metric_value: Decimal | float | int
    period: str
    formula_version: str | None = Field(
        default=None, description="If derived (e.g. via FinanceToolkit), the formula version used."
    )


class Catalyst(_FactBase):
    kind: Literal[FactKind.CATALYST] = FactKind.CATALYST
    catalyst_type: CatalystType
    expected_date: date | None = None
    confirmed_date: date | None = None
    binary: bool = False
    expected_magnitude_pct: float | None = None
    notes: str | None = None


class OptionsChain(_FactBase):
    kind: Literal[FactKind.OPTIONS_CHAIN] = FactKind.OPTIONS_CHAIN
    expiration: date
    strike: Decimal
    option_type: Literal["call", "put"]
    bid: Decimal | None = None
    ask: Decimal | None = None
    last: Decimal | None = None
    volume: int | None = Field(default=None, ge=0)
    open_interest: int | None = Field(default=None, ge=0)
    implied_volatility: float | None = Field(default=None, ge=0.0)
    delta: float | None = Field(default=None, ge=-1.0, le=1.0)
    gamma: float | None = None
    theta: float | None = None
    vega: float | None = None


class Holding13F(_FactBase):
    kind: Literal[FactKind.HOLDING_13F] = FactKind.HOLDING_13F
    filer_cik: str
    filer_name: str
    shares_held: int = Field(ge=0)
    value_usd: Decimal = Field(ge=0)
    pct_of_portfolio: float | None = Field(default=None, ge=0.0, le=100.0)
    period_end: date = Field(description="The 13F reporting quarter's end date.")
    is_new_position: bool = Field(
        default=False, description="Absent from this filer's immediately prior 13F."
    )
    is_closed_position: bool = Field(
        default=False, description="Present in the prior 13F, absent from this one (shares=0)."
    )


class Transcript(_FactBase):
    kind: Literal[FactKind.TRANSCRIPT] = FactKind.TRANSCRIPT
    event_type: Literal["earnings_call", "investor_day", "conference"]
    period: str = Field(description="e.g. 'Q4 2025'")
    speaker_role: Literal["ceo", "cfo", "analyst", "other", "operator"]
    speaker_name: str | None = None
    segment: Literal["prepared_remarks", "qa"]
    text: str
    sentiment_score: float | None = Field(default=None, ge=-1.0, le=1.0)


class EconomicIndicator(_FactBase):
    kind: Literal[FactKind.ECONOMIC_INDICATOR] = FactKind.ECONOMIC_INDICATOR
    series_id: str = Field(description="Upstream series identifier, e.g. FRED's 'GDP'.")
    value: Decimal
    period: str = Field(description="e.g. '2025-Q4' or '2026-05' depending on series frequency.")
    revision_number: int = Field(
        default=0, ge=0, description="0 = initial release; incremented per later restatement."
    )


# Discriminated union — useful at boundary parsing time.
Fact = Annotated[
    Quote
    | Filing
    | EarningsEvent
    | TrialUpdate
    | InsiderTransaction
    | AnalystAction
    | NewsItem
    | FundamentalMetric
    | Catalyst
    | OptionsChain
    | Holding13F
    | Transcript
    | EconomicIndicator,
    Field(discriminator="kind"),
]


def utcnow() -> datetime:
    return datetime.now(tz=UTC)


def canonical_payload(model: BaseModel) -> str:
    """Stable JSON encoding for content hashing across processes."""
    return json.dumps(model.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
