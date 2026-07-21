"""Point-in-time queries (ADR-0031): facts_as_of, universe_as_of."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from finforge_core.models.facts import FundamentalMetric, Quote
from finforge_store.db import EvidenceStore
from finforge_store.queries.temporal import facts_as_of, universe_as_of
from finforge_store.writers.facts import write_fact
from finforge_store.writers.securities import close_security_period, register_security


def test_facts_as_of_excludes_later_observation(store: EvidenceStore) -> None:
    early = Quote(
        ticker="MNKD",
        source="finnhub:quote",
        fetched_at=datetime(2026, 1, 1, tzinfo=UTC),
        observed_at=datetime(2026, 1, 1, tzinfo=UTC),
        price=Decimal("4"),
    )
    later = Quote(
        ticker="MNKD",
        source="finnhub:quote",
        fetched_at=datetime(2026, 1, 1, tzinfo=UTC),  # fetched same day, bulk backfill
        observed_at=datetime(2026, 6, 1, tzinfo=UTC),  # but is ABOUT a later moment
        price=Decimal("7"),
    )
    write_fact(store, early)
    write_fact(store, later)

    visible = facts_as_of(store, "MNKD", datetime(2026, 3, 1, tzinfo=UTC))

    assert [f.price for f in visible] == [Decimal("4")]


def test_facts_as_of_restatement_is_invisible_before_it_was_filed(store: EvidenceStore) -> None:
    original = FundamentalMetric(
        ticker="MNKD",
        source="sec:10-Q",
        fetched_at=datetime(2026, 5, 1, tzinfo=UTC),
        observed_at=datetime(2026, 5, 1, tzinfo=UTC),  # the original 10-Q's filing date
        metric_name="revenue",
        metric_value=Decimal("100"),
        period="Q1 2026",
    )
    restated = FundamentalMetric(
        ticker="MNKD",
        source="sec:10-Q/A",
        fetched_at=datetime(2026, 8, 1, tzinfo=UTC),
        observed_at=datetime(2026, 8, 1, tzinfo=UTC),  # the amendment's OWN filing date
        metric_name="revenue",
        metric_value=Decimal("90"),
        period="Q1 2026",  # same period, corrected value
    )
    write_fact(store, original)
    write_fact(store, restated)

    # As of June, only the original filing existed - the future restatement must not leak back.
    visible = facts_as_of(
        store, "MNKD", datetime(2026, 6, 1, tzinfo=UTC), kind="fundamental_metric"
    )

    assert len(visible) == 1
    assert visible[0].metric_value == Decimal("100")


def test_facts_as_of_filters_by_kind(store: EvidenceStore) -> None:
    ts = datetime(2026, 1, 1, tzinfo=UTC)
    write_fact(
        store,
        Quote(ticker="MNKD", source="x:y", fetched_at=ts, observed_at=ts, price=Decimal("1")),
    )
    write_fact(
        store,
        FundamentalMetric(
            ticker="MNKD",
            source="x:y",
            fetched_at=ts,
            observed_at=ts,
            metric_name="revenue",
            metric_value=Decimal("1"),
            period="Q1",
        ),
    )

    quotes = facts_as_of(store, "MNKD", ts, kind="quote")

    assert len(quotes) == 1
    assert isinstance(quotes[0], Quote)


def test_facts_as_of_orders_chronologically(store: EvidenceStore) -> None:
    for day, price in [(3, "3"), (1, "1"), (2, "2")]:
        ts = datetime(2026, 1, day, tzinfo=UTC)
        write_fact(
            store,
            Quote(ticker="MNKD", source="x:y", fetched_at=ts, observed_at=ts, price=Decimal(price)),
        )

    visible = facts_as_of(store, "MNKD", datetime(2026, 1, 31, tzinfo=UTC))

    assert [f.price for f in visible] == [Decimal("1"), Decimal("2"), Decimal("3")]


def test_universe_as_of_excludes_ticker_before_it_was_active(store: EvidenceStore) -> None:
    register_security(store, ticker="NEWCO", active_from="2026-06-01T00:00:00+00:00")

    assert "NEWCO" not in universe_as_of(store, datetime(2026, 1, 1, tzinfo=UTC))
    assert "NEWCO" in universe_as_of(store, datetime(2026, 7, 1, tzinfo=UTC))


def test_universe_as_of_excludes_delisted_ticker_after_close(store: EvidenceStore) -> None:
    register_security(store, ticker="GONE", active_from="2020-01-01T00:00:00+00:00")
    close_security_period(
        store,
        ticker="GONE",
        active_from="2020-01-01T00:00:00+00:00",
        active_to="2026-01-01T00:00:00+00:00",
        delisted_reason="acquired",
    )

    assert "GONE" in universe_as_of(store, datetime(2025, 6, 1, tzinfo=UTC))
    assert "GONE" not in universe_as_of(store, datetime(2026, 6, 1, tzinfo=UTC))


def test_universe_as_of_survivorship_safe_historical_snapshot(store: EvidenceStore) -> None:
    """The whole point: a historical universe scan must not reflect today's survivors only."""
    register_security(store, ticker="SURVIVOR", active_from="2020-01-01T00:00:00+00:00")
    register_security(store, ticker="DELISTED", active_from="2020-01-01T00:00:00+00:00")
    close_security_period(
        store,
        ticker="DELISTED",
        active_from="2020-01-01T00:00:00+00:00",
        active_to="2022-01-01T00:00:00+00:00",
        delisted_reason="bankruptcy",
    )

    snapshot_2021 = universe_as_of(store, datetime(2021, 6, 1, tzinfo=UTC))

    assert set(snapshot_2021) == {"SURVIVOR", "DELISTED"}
