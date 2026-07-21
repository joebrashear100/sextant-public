"""Tests for criterion 9 — Liquidity (dollar-volume, deterministic)."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING

import pytest
from finforge_core.models.facts import Quote
from finforge_core.protocols import Scorer
from finforge_scorer.criterion_09_liquidity import (
    CRITERION_ID,
    CRITERION_NAME,
    LiquidityScorer,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from finforge_core.models.facts import Fact
    from finforge_core.models.state import TradingStateSnapshot

    SnapshotFactory = Callable[[Sequence[Fact]], TradingStateSnapshot]


def test_scorer_protocol_compliance() -> None:
    s: Scorer = LiquidityScorer()
    assert s.criterion_id == CRITERION_ID
    assert s.criterion_name == CRITERION_NAME


def test_no_quote_returns_zero(make_snapshot: SnapshotFactory) -> None:
    s = LiquidityScorer()
    result = s.score(make_snapshot([]))
    assert result.score == 0.0
    assert result.evidence_fact_ids == []


def test_quote_without_volume_returns_zero(
    quote: Quote,
    make_snapshot: SnapshotFactory,
) -> None:
    s = LiquidityScorer()
    assert s.score(make_snapshot([quote])).score == 0.0


def test_dollar_volume_scales(
    quote_with_volume: Quote,
    make_snapshot: SnapshotFactory,
) -> None:
    # $5.25 x 750,000 = $3,937,500 ADV / $5M = 0.7875.
    s = LiquidityScorer()
    result = s.score(make_snapshot([quote_with_volume]))
    assert result.score == pytest.approx(0.7875)
    assert quote_with_volume.content_hash in result.evidence_fact_ids


def test_high_dollar_volume_caps_at_one(
    today: datetime,
    make_snapshot: SnapshotFactory,
) -> None:
    q = Quote(
        ticker="MNKD",
        source="finnhub:quote",
        fetched_at=today,
        observed_at=today,
        price=Decimal("5.25"),
        volume=5_000_000,  # $26.25M ADV -> caps at 1.0
    )
    assert LiquidityScorer().score(make_snapshot([q])).score == 1.0


def test_uses_most_recent_quote(
    today: datetime,
    make_snapshot: SnapshotFactory,
) -> None:
    older = Quote(
        ticker="MNKD",
        source="finnhub:quote",
        fetched_at=today,
        observed_at=today - timedelta(days=2),
        price=Decimal("5.00"),
        volume=100_000,
    )
    newer = Quote(
        ticker="MNKD",
        source="finnhub:quote",
        fetched_at=today,
        observed_at=today,
        price=Decimal("5.25"),
        volume=900_000,  # $4,725,000 / $5M = 0.945
    )
    result = LiquidityScorer().score(make_snapshot([older, newer]))
    assert result.score == pytest.approx(0.945)
    assert newer.content_hash in result.evidence_fact_ids
    assert older.content_hash not in result.evidence_fact_ids
