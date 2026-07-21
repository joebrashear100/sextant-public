"""Sentiment analyst — fixture-replay tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from finforge_agents.analysts.sentiment import (
    AGENT_NAME,
    PROMPT_VERSION,
    SentimentAnalyst,
    SentimentOutput,
)
from finforge_core.models.facts import NewsItem, Quote
from finforge_core.models.state import TradingStateSnapshot
from finforge_core.protocols import Agent


@pytest.fixture
def state_with_news() -> TradingStateSnapshot:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    return TradingStateSnapshot(
        snapshot_id="snap-sentiment-1",
        ticker="MNKD",
        as_of=today,
        facts=[
            NewsItem(
                ticker="MNKD",
                source="finnhub:news",
                fetched_at=today,
                observed_at=today - timedelta(days=2),
                headline="Analysts revisit Tyvaso DPI ahead of PDUFA.",
                publisher="Reuters",
                sentiment=0.4,
            ),
            NewsItem(
                ticker="MNKD",
                source="finnhub:news",
                fetched_at=today,
                observed_at=today - timedelta(days=5),
                headline="MNKD Q1 prints in line with consensus.",
                publisher="Bloomberg",
                sentiment=0.1,
            ),
            Quote(
                ticker="MNKD",
                source="finnhub:quote",
                fetched_at=today,
                observed_at=today,
                price=Decimal("5.25"),
            ),
        ],
        correlation_id="corr-sentiment",
    )


def test_agent_protocol_compliance() -> None:
    a: Agent = SentimentAnalyst()
    assert a.name == AGENT_NAME


def test_run_produces_typed_output(state_with_news: TradingStateSnapshot) -> None:
    a = SentimentAnalyst()
    result = a.run(state_with_news)
    assert result.agent_name == "sentiment"
    assert result.ticker == "MNKD"
    assert result.prompt_version == PROMPT_VERSION
    output = SentimentOutput.model_validate(result.output)
    assert output.ticker == "MNKD"
    assert -1.0 <= output.aggregate_sentiment <= 1.0
    assert 0.0 <= output.confidence <= 1.0


def test_run_records_evidence(state_with_news: TradingStateSnapshot) -> None:
    a = SentimentAnalyst()
    result = a.run(state_with_news)
    # 2 news items; quote ignored
    assert len(result.evidence_fact_ids) == 2


def test_run_propagates_correlation_id(
    state_with_news: TradingStateSnapshot,
) -> None:
    a = SentimentAnalyst()
    result = a.run(state_with_news)
    assert result.correlation_id == "corr-sentiment"


def test_run_records_token_usage(state_with_news: TradingStateSnapshot) -> None:
    a = SentimentAnalyst()
    result = a.run(state_with_news)
    assert result.input_tokens == 410
    assert result.output_tokens == 95
    assert result.model_name == "claude-haiku-4-5-fixture"


def test_run_unknown_ticker_raises() -> None:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    state = TradingStateSnapshot(snapshot_id="s", ticker="UNKNOWN_TICKER", as_of=today, facts=[])
    a = SentimentAnalyst()
    with pytest.raises(FileNotFoundError):
        a.run(state)
