"""Tests for criterion 12 — Not chasing (30-day distance-from-high)."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING

import pytest
from finforge_core.models.facts import Quote
from finforge_core.protocols import Scorer
from finforge_scorer.criterion_12_not_chasing import (
    CRITERION_ID,
    CRITERION_NAME,
    NotChasingScorer,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from finforge_core.models.facts import Fact
    from finforge_core.models.state import TradingStateSnapshot

    SnapshotFactory = Callable[[Sequence[Fact]], TradingStateSnapshot]


def _quote(today: datetime, *, days_ago: int, price: str) -> Quote:
    return Quote(
        ticker="MNKD",
        source="finnhub:quote",
        fetched_at=today,
        observed_at=today - timedelta(days=days_ago),
        price=Decimal(price),
    )


def test_scorer_protocol_compliance() -> None:
    s: Scorer = NotChasingScorer()
    assert s.criterion_id == CRITERION_ID
    assert s.criterion_name == CRITERION_NAME


def test_insufficient_history_is_neutral(
    quote: Quote,
    make_snapshot: SnapshotFactory,
) -> None:
    s = NotChasingScorer()
    assert s.score(make_snapshot([])).score == 0.5
    one = s.score(make_snapshot([quote]))
    assert one.score == 0.5
    assert one.confidence == 0.2


def test_well_below_high_earns_full_credit(
    today: datetime,
    make_snapshot: SnapshotFactory,
) -> None:
    # high 10.00, current 8.00 -> 20% below -> 1.0.
    facts = [_quote(today, days_ago=10, price="10.00"), _quote(today, days_ago=0, price="8.00")]
    result = NotChasingScorer().score(make_snapshot(facts))
    assert result.score == pytest.approx(1.0)
    assert result.confidence == 0.7


def test_at_the_high_is_chasing(
    today: datetime,
    make_snapshot: SnapshotFactory,
) -> None:
    facts = [_quote(today, days_ago=10, price="9.00"), _quote(today, days_ago=0, price="10.00")]
    assert NotChasingScorer().score(make_snapshot(facts)).score == pytest.approx(0.0)


def test_partial_distance_scales(
    today: datetime,
    make_snapshot: SnapshotFactory,
) -> None:
    # high 10.00, current 9.00 -> 10% below -> 0.10/0.20 = 0.5.
    facts = [_quote(today, days_ago=10, price="10.00"), _quote(today, days_ago=0, price="9.00")]
    assert NotChasingScorer().score(make_snapshot(facts)).score == pytest.approx(0.5)
