"""Tests for the Fact taxonomy."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from finforge_core.enums import CatalystType, FactKind
from finforge_core.models.facts import (
    AnalystAction,
    Catalyst,
    EarningsEvent,
    Filing,
    FundamentalMetric,
    InsiderTransaction,
    NewsItem,
    Quote,
    TrialUpdate,
    canonical_payload,
    utcnow,
)
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError


def test_quote_construction(sample_quote: Quote) -> None:
    assert sample_quote.kind is FactKind.QUOTE
    assert sample_quote.ticker == "MNKD"
    assert sample_quote.price == Decimal("5.25")


def test_quote_is_frozen(sample_quote: Quote) -> None:
    with pytest.raises(ValidationError):
        sample_quote.price = Decimal("99")  # type: ignore[misc]


def test_content_hash_is_stable(sample_quote: Quote) -> None:
    h1 = sample_quote.content_hash
    h2 = sample_quote.content_hash
    assert h1 == h2
    assert len(h1) == 64


def test_content_hash_excludes_fetched_at() -> None:
    observed = datetime(2026, 5, 15, 11, 59, 59, tzinfo=UTC)
    a = Quote(
        ticker="MNKD",
        source="finnhub:quote",
        fetched_at=datetime(2026, 5, 15, 12, 0, 0, tzinfo=UTC),
        observed_at=observed,
        price=Decimal("5.25"),
    )
    b = Quote(
        ticker="MNKD",
        source="finnhub:quote",
        fetched_at=datetime(2026, 5, 15, 13, 0, 0, tzinfo=UTC),
        observed_at=observed,
        price=Decimal("5.25"),
    )
    assert a.content_hash == b.content_hash


def test_content_hash_changes_on_payload_change(sample_quote: Quote) -> None:
    different = sample_quote.model_copy(update={"price": Decimal("5.30")})
    assert different.content_hash != sample_quote.content_hash


def test_currency_must_be_three_letters() -> None:
    with pytest.raises(ValidationError):
        Quote(
            ticker="MNKD",
            source="finnhub:quote",
            fetched_at=utcnow(),
            observed_at=utcnow(),
            price=Decimal("5"),
            currency="USDX",
        )


def test_filing_requires_form_type() -> None:
    f = Filing(
        ticker="MNKD",
        source="sec:edgar",
        fetched_at=utcnow(),
        observed_at=utcnow(),
        form_type="8-K",
        accession_number="0001213900-26-000001",
        filed_at=utcnow(),
        item_codes=["Item 8.01"],
    )
    assert f.kind is FactKind.FILING


def test_trial_update_nct_pattern() -> None:
    with pytest.raises(ValidationError):
        TrialUpdate(
            ticker="MNKD",
            source="ctgov:v2",
            fetched_at=utcnow(),
            observed_at=utcnow(),
            nct_id="bad-id",
            indication="DM",
            phase="Phase 3",
            status="Recruiting",
        )


def test_insider_transaction_shapes() -> None:
    tx = InsiderTransaction(
        ticker="MNKD",
        source="sec:form4",
        fetched_at=utcnow(),
        observed_at=utcnow(),
        insider_name="Jane Doe",
        insider_title="CEO",
        transaction_type="buy",
        shares=10_000,
        price_per_share=Decimal("5.10"),
        transaction_date=date(2026, 5, 14),
    )
    assert tx.shares == 10_000


def test_analyst_action_shapes() -> None:
    a = AnalystAction(
        ticker="MNKD",
        source="finnhub:recommendations",
        fetched_at=utcnow(),
        observed_at=utcnow(),
        firm="HC Wainwright",
        action="upgrade",
        new_rating="Buy",
        old_rating="Hold",
        new_price_target=Decimal("9.0"),
    )
    assert a.action == "upgrade"


def test_news_sentiment_bounds() -> None:
    with pytest.raises(ValidationError):
        NewsItem(
            ticker="MNKD",
            source="finnhub:news",
            fetched_at=utcnow(),
            observed_at=utcnow(),
            headline="X",
            publisher="Y",
            sentiment=2.5,
        )


def test_fundamental_metric_payload_version_default() -> None:
    m = FundamentalMetric(
        ticker="MNKD",
        source="finance_toolkit:current_ratio",
        fetched_at=utcnow(),
        observed_at=utcnow(),
        metric_name="current_ratio",
        metric_value=Decimal("1.4"),
        period="2025Q4",
    )
    assert m.payload_version == 1


def test_catalyst_construction() -> None:
    c = Catalyst(
        ticker="MNKD",
        source="biopharmcatalyst:scrape",
        fetched_at=utcnow(),
        observed_at=utcnow(),
        catalyst_type=CatalystType.PDUFA,
        expected_date=date(2026, 5, 29),
        binary=True,
        notes="Tyvaso DPI sNDA",
    )
    assert c.catalyst_type is CatalystType.PDUFA


def test_canonical_payload_is_stable_across_calls(sample_quote: Quote) -> None:
    a = canonical_payload(sample_quote)
    b = canonical_payload(sample_quote)
    assert a == b


def test_earnings_surprise_optional() -> None:
    e = EarningsEvent(
        ticker="MNKD",
        source="finnhub:earnings",
        fetched_at=utcnow(),
        observed_at=utcnow(),
        period="Q1 2026",
    )
    assert e.eps_actual is None


@given(
    price=st.decimals(min_value="0.01", max_value="100000", places=2, allow_nan=False),
    volume=st.integers(min_value=0, max_value=1_000_000_000),
)
def test_quote_property_construct(price: Decimal, volume: int) -> None:
    q = Quote(
        ticker="MNKD",
        source="x:y",
        fetched_at=utcnow(),
        observed_at=utcnow(),
        price=price,
        volume=volume,
    )
    assert q.price == price
    assert q.volume == volume
    assert len(q.content_hash) == 64


@given(
    ticker=st.text(min_size=1, max_size=10).filter(lambda s: s.strip()),
    fav=st.floats(min_value=0.0, max_value=1.0),
)
def test_canonical_payload_deterministic(ticker: str, fav: float) -> None:
    q = Quote(
        ticker=ticker.strip()[:10] or "X",
        source="t:s",
        fetched_at=utcnow(),
        observed_at=utcnow(),
        price=Decimal("1"),
    )
    a = canonical_payload(q)
    b = canonical_payload(q)
    assert a == b
