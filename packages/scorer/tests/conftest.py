"""Scorer test fixtures."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from finforge_core.enums import CatalystType
from finforge_core.models.facts import (
    AnalystAction,
    Catalyst,
    Fact,
    Filing,
    FundamentalMetric,
    InsiderTransaction,
    Quote,
)
from finforge_core.models.portfolio import Position
from finforge_core.models.state import TradingStateSnapshot

TODAY = datetime(2026, 5, 15, 12, 0, 0, tzinfo=UTC)


@pytest.fixture
def today() -> datetime:
    return TODAY


@pytest.fixture
def upcoming_catalyst() -> Catalyst:
    return Catalyst(
        ticker="MNKD",
        source="biopharmcatalyst:scrape",
        fetched_at=TODAY,
        observed_at=TODAY,
        catalyst_type=CatalystType.PDUFA,
        expected_date=date(2026, 5, 29),
        binary=True,
        notes="Tyvaso DPI sNDA",
    )


@pytest.fixture
def far_future_catalyst() -> Catalyst:
    return Catalyst(
        ticker="MNKD",
        source="biopharmcatalyst:scrape",
        fetched_at=TODAY,
        observed_at=TODAY,
        catalyst_type=CatalystType.EARNINGS,
        expected_date=(TODAY + timedelta(days=200)).date(),
        binary=False,
    )


@pytest.fixture
def recent_8k() -> Filing:
    filed = TODAY - timedelta(days=10)
    return Filing(
        ticker="MNKD",
        source="sec:edgar",
        fetched_at=TODAY,
        observed_at=filed,
        form_type="8-K",
        accession_number="0001213900-26-000040",
        filed_at=filed,
        item_codes=["Item 8.01"],
    )


@pytest.fixture
def stale_8k() -> Filing:
    filed = TODAY - timedelta(days=200)
    return Filing(
        ticker="MNKD",
        source="sec:edgar",
        fetched_at=TODAY,
        observed_at=filed,
        form_type="8-K",
        accession_number="0001213900-25-000900",
        filed_at=filed,
        item_codes=["Item 8.01"],
    )


@pytest.fixture
def quote() -> Quote:
    return Quote(
        ticker="MNKD",
        source="finnhub:quote",
        fetched_at=TODAY,
        observed_at=TODAY,
        price=Decimal("5.25"),
    )


SnapshotFactory = Callable[[Sequence[Fact]], TradingStateSnapshot]


@pytest.fixture
def make_snapshot() -> SnapshotFactory:
    """Return a callable that builds a TradingStateSnapshot from a list of facts."""

    def _make(facts: Sequence[Fact]) -> TradingStateSnapshot:
        return TradingStateSnapshot(
            snapshot_id="snap-1",
            ticker="MNKD",
            as_of=TODAY,
            facts=list(facts),
        )

    return _make


SnapshotFullFactory = Callable[
    [Sequence[Fact], Sequence[Position], dict[str, object] | None],
    TradingStateSnapshot,
]


@pytest.fixture
def make_full_snapshot() -> SnapshotFullFactory:
    """Return a callable producing a snapshot with positions + metadata."""

    def _make(
        facts: Sequence[Fact],
        positions: Sequence[Position] = (),
        metadata: dict[str, object] | None = None,
    ) -> TradingStateSnapshot:
        return TradingStateSnapshot(
            snapshot_id="snap-1",
            ticker="MNKD",
            as_of=TODAY,
            facts=list(facts),
            positions=list(positions),
            metadata=dict(metadata or {}),
        )

    return _make


@pytest.fixture
def analyst_buy() -> AnalystAction:
    return AnalystAction(
        ticker="MNKD",
        source="finnhub:analyst",
        fetched_at=TODAY,
        observed_at=TODAY - timedelta(days=5),
        firm="Cowen",
        action="upgrade",
        new_rating="Buy",
        old_rating="Hold",
    )


@pytest.fixture
def analyst_outperform_old() -> AnalystAction:
    return AnalystAction(
        ticker="MNKD",
        source="finnhub:analyst",
        fetched_at=TODAY,
        observed_at=TODAY - timedelta(days=200),
        firm="Cowen",
        action="initiate",
        new_rating="Outperform",
    )


@pytest.fixture
def analyst_neutral() -> AnalystAction:
    return AnalystAction(
        ticker="MNKD",
        source="finnhub:analyst",
        fetched_at=TODAY,
        observed_at=TODAY - timedelta(days=2),
        firm="Cowen",
        action="reiterate",
        new_rating="Hold",
    )


@pytest.fixture
def insider_buy() -> InsiderTransaction:
    return InsiderTransaction(
        ticker="MNKD",
        source="sec:form4",
        fetched_at=TODAY,
        observed_at=TODAY - timedelta(days=3),
        insider_name="Jane Doe",
        insider_title="CFO",
        transaction_type="buy",
        shares=10_000,
        price_per_share=Decimal("5.10"),
        transaction_date=(TODAY - timedelta(days=3)).date(),
    )


@pytest.fixture
def insider_sell() -> InsiderTransaction:
    return InsiderTransaction(
        ticker="MNKD",
        source="sec:form4",
        fetched_at=TODAY,
        observed_at=TODAY - timedelta(days=4),
        insider_name="John Smith",
        insider_title="VP",
        transaction_type="sell",
        shares=5_000,
        price_per_share=Decimal("5.40"),
        transaction_date=(TODAY - timedelta(days=4)).date(),
    )


@pytest.fixture
def insider_buy_old() -> InsiderTransaction:
    return InsiderTransaction(
        ticker="MNKD",
        source="sec:form4",
        fetched_at=TODAY,
        observed_at=TODAY - timedelta(days=180),
        insider_name="Old Director",
        transaction_type="buy",
        shares=1_000,
        transaction_date=(TODAY - timedelta(days=180)).date(),
    )


@pytest.fixture
def fred_metric_positive() -> FundamentalMetric:
    return FundamentalMetric(
        ticker="MNKD",
        source="fred:series",
        fetched_at=TODAY,
        observed_at=TODAY - timedelta(days=1),
        metric_name="fred:DGS10",
        metric_value=Decimal("4.25"),
        period="2026-05",
    )


@pytest.fixture
def fred_metric_zero() -> FundamentalMetric:
    return FundamentalMetric(
        ticker="MNKD",
        source="fred:series",
        fetched_at=TODAY,
        observed_at=TODAY - timedelta(days=1),
        metric_name="fred:VIX",
        metric_value=Decimal("0"),
        period="2026-05",
    )


def make_pe(value: float) -> FundamentalMetric:
    return FundamentalMetric(
        ticker="MNKD",
        source="finnhub:fundamentals",
        fetched_at=TODAY,
        observed_at=TODAY - timedelta(days=1),
        metric_name="PE_ratio",
        metric_value=Decimal(str(value)),
        period="TTM",
    )


@pytest.fixture
def quote_with_volume() -> Quote:
    return Quote(
        ticker="MNKD",
        source="finnhub:quote",
        fetched_at=TODAY,
        observed_at=TODAY,
        price=Decimal("5.25"),
        volume=750_000,
    )


@pytest.fixture
def position_with_invalidation() -> Position:
    return Position(
        ticker="MNKD",
        name="MannKind",
        thesis="Tyvaso DPI ramp drives a >50% revenue inflection by FY27.",
        invalidation="Tyvaso DPI Q2'26 sales below $50M.",
    )


@pytest.fixture
def position_no_invalidation() -> Position:
    return Position(
        ticker="MNKD",
        name="MannKind",
        thesis="Long thesis",
        invalidation="",
    )
