"""Capacity view renderer."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from finforge_core.models.facts import Quote
from finforge_store.db import EvidenceStore
from finforge_store.writers.facts import write_fact
from finforge_store.writers.securities import register_security
from finforge_views.capacity import render_capacity

NOW = datetime(2026, 7, 3, tzinfo=UTC)


def _store(tmp_path):  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def test_render_capacity_empty_universe(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    text = render_capacity(store, NOW)
    assert "# Capacity tags" in text
    assert "No tickers in the survivorship-safe universe" in text
    store.close()


def test_render_capacity_rows(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    register_security(store, ticker="MNKD", active_from="2020-01-01")
    write_fact(
        store,
        Quote(
            ticker="MNKD",
            source="test:quote",
            fetched_at=NOW,
            observed_at=NOW - timedelta(days=1),
            price=Decimal("5.00"),
            volume=1_000_000,
        ),
    )
    text = render_capacity(store, NOW)
    assert "MNKD" in text
    assert "$5,000,000" in text
    assert "Observational only" in text
    store.close()
