"""Shared fixtures for core tests."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from finforge_core.models.facts import Quote


@pytest.fixture
def sample_quote() -> Quote:
    return Quote(
        ticker="MNKD",
        source="finnhub:quote",
        fetched_at=datetime(2026, 5, 15, 12, 0, 0, tzinfo=UTC),
        observed_at=datetime(2026, 5, 15, 11, 59, 59, tzinfo=UTC),
        price=Decimal("5.25"),
        currency="USD",
        bid=Decimal("5.24"),
        ask=Decimal("5.26"),
        volume=1_500_000,
    )
