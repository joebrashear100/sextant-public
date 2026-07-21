"""Factor-tilt view renderer."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from finforge_core.models.facts import FundamentalMetric, Quote
from finforge_store.db import EvidenceStore
from finforge_store.writers.facts import write_fact
from finforge_store.writers.securities import register_security
from finforge_views.factor_exposure import render_factor_tilt

NOW = datetime(2026, 7, 3, tzinfo=UTC)


def _store(tmp_path):  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def test_render_factor_tilt_empty_universe(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    text = render_factor_tilt(store, NOW)
    assert "# Factor tilt" in text
    assert "No tickers in the survivorship-safe universe" in text
    store.close()


def test_render_factor_tilt_rows_and_withheld_composite(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    register_security(store, ticker="MNKD", active_from="2020-01-01")
    register_security(store, ticker="QUIET", active_from="2020-01-01")
    write_fact(
        store,
        Quote(
            ticker="MNKD",
            source="test:quote",
            fetched_at=NOW,
            observed_at=NOW - timedelta(days=1),
            price=Decimal("5.00"),
        ),
    )
    write_fact(
        store,
        FundamentalMetric(
            ticker="MNKD",
            source="test:fundamentals",
            fetched_at=NOW,
            observed_at=NOW - timedelta(days=1),
            metric_name="book_value_per_share",
            metric_value=Decimal("3.00"),
            period="TTM",
        ),
    )
    write_fact(
        store,
        FundamentalMetric(
            ticker="MNKD",
            source="test:fundamentals",
            fetched_at=NOW,
            observed_at=NOW - timedelta(days=1),
            metric_name="return_on_equity",
            metric_value=Decimal("0.10"),
            period="TTM",
        ),
    )
    # QUIET has no fundamentals and no quotes at all - stays in the universe
    # table but every factor (and the composite) is honestly withheld.
    text = render_factor_tilt(store, NOW)
    assert "MNKD" in text
    assert "QUIET" in text
    assert "Observational (ADR-0036)" in text
    assert "withheld" in text  # QUIET's row
    store.close()
