"""Tests for criterion 10 — Management quality (deterministic stub)."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from finforge_core.models.facts import InsiderTransaction
from finforge_core.protocols import Scorer
from finforge_scorer.criterion_10_management_quality import (
    CRITERION_ID,
    CRITERION_NAME,
    ManagementQualityScorer,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from finforge_core.models.facts import Fact
    from finforge_core.models.state import TradingStateSnapshot

    SnapshotFactory = Callable[[Sequence[Fact]], TradingStateSnapshot]


def test_scorer_protocol_compliance(today: datetime) -> None:
    s: Scorer = ManagementQualityScorer(today=today)
    assert s.criterion_id == CRITERION_ID
    assert s.criterion_name == CRITERION_NAME


def test_no_transactions_returns_flat(today: datetime, make_snapshot: SnapshotFactory) -> None:
    s = ManagementQualityScorer(today=today)
    result = s.score(make_snapshot([]))
    assert result.score == 0.5


def test_net_buying_scores_high(
    today: datetime,
    insider_buy: InsiderTransaction,
    make_snapshot: SnapshotFactory,
) -> None:
    s = ManagementQualityScorer(today=today)
    result = s.score(make_snapshot([insider_buy]))
    assert result.score == 0.7
    assert insider_buy.content_hash in result.evidence_fact_ids
    assert "net buying" in result.rationale


def test_net_selling_scores_low(
    today: datetime,
    insider_sell: InsiderTransaction,
    make_snapshot: SnapshotFactory,
) -> None:
    s = ManagementQualityScorer(today=today)
    result = s.score(make_snapshot([insider_sell]))
    assert result.score == 0.3
    assert insider_sell.content_hash in result.evidence_fact_ids


def test_balanced_buys_and_sells_scores_flat(
    today: datetime,
    insider_buy: InsiderTransaction,
    insider_sell: InsiderTransaction,
    make_snapshot: SnapshotFactory,
) -> None:
    s = ManagementQualityScorer(today=today)
    result = s.score(make_snapshot([insider_buy, insider_sell]))
    assert result.score == 0.5
    assert "balanced" in result.rationale


def test_old_transaction_excluded(
    today: datetime,
    insider_buy_old: InsiderTransaction,
    make_snapshot: SnapshotFactory,
) -> None:
    s = ManagementQualityScorer(today=today)
    result = s.score(make_snapshot([insider_buy_old]))
    assert result.score == 0.5
    assert insider_buy_old.content_hash not in result.evidence_fact_ids
