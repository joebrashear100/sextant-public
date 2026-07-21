"""Test fixtures: in-memory store + sample facts."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from finforge_core.models.facts import Quote
from finforge_store.db import EvidenceStore


@pytest.fixture
def store(tmp_path) -> Iterator[EvidenceStore]:  # type: ignore[no-untyped-def]
    s = EvidenceStore(tmp_path / "evidence.db")
    yield s
    s.close()


@pytest.fixture
def quote_finnhub() -> Quote:
    ts = datetime(2026, 5, 15, 12, 0, 0, tzinfo=UTC)
    return Quote(
        ticker="MNKD",
        source="finnhub:quote",
        fetched_at=ts,
        observed_at=ts,
        price=Decimal("5.25"),
        currency="USD",
    )


@pytest.fixture
def quote_yfinance() -> Quote:
    ts = datetime(2026, 5, 15, 12, 0, 0, tzinfo=UTC)
    return Quote(
        ticker="MNKD",
        source="yfinance:quote",
        fetched_at=ts,
        observed_at=ts,
        price=Decimal("5.26"),
        currency="USD",
    )
