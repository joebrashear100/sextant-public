"""News analyst — fixture-replay tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from finforge_agents.analysts.news import (
    AGENT_NAME,
    PROMPT_VERSION,
    NewsAnalyst,
    NewsOutput,
)
from finforge_core.models.facts import Filing, NewsItem
from finforge_core.models.state import TradingStateSnapshot
from finforge_core.protocols import Agent


@pytest.fixture
def state_with_news_and_filings() -> TradingStateSnapshot:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    return TradingStateSnapshot(
        snapshot_id="snap-news-1",
        ticker="MNKD",
        as_of=today,
        facts=[
            NewsItem(
                ticker="MNKD",
                source="finnhub:news",
                fetched_at=today,
                observed_at=today - timedelta(days=3),
                headline="FDA accepts Tyvaso DPI sNDA.",
                publisher="Reuters",
            ),
            Filing(
                ticker="MNKD",
                source="sec:edgar",
                fetched_at=today,
                observed_at=today - timedelta(days=10),
                form_type="8-K",
                accession_number="0001213900-26-000040",
                filed_at=today - timedelta(days=10),
                item_codes=["Item 8.01"],
                summary="sNDA acceptance",
            ),
        ],
        correlation_id="corr-news",
    )


def test_agent_protocol_compliance() -> None:
    a: Agent = NewsAnalyst()
    assert a.name == AGENT_NAME


def test_run_produces_typed_output(
    state_with_news_and_filings: TradingStateSnapshot,
) -> None:
    a = NewsAnalyst()
    result = a.run(state_with_news_and_filings)
    assert result.agent_name == "news"
    assert result.ticker == "MNKD"
    assert result.prompt_version == PROMPT_VERSION
    output = NewsOutput.model_validate(result.output)
    assert output.ticker == "MNKD"
    assert output.surprises_count >= 0


def test_run_records_evidence(
    state_with_news_and_filings: TradingStateSnapshot,
) -> None:
    a = NewsAnalyst()
    result = a.run(state_with_news_and_filings)
    # 1 news + 1 filing
    assert len(result.evidence_fact_ids) == 2


def test_run_propagates_correlation_id(
    state_with_news_and_filings: TradingStateSnapshot,
) -> None:
    a = NewsAnalyst()
    result = a.run(state_with_news_and_filings)
    assert result.correlation_id == "corr-news"


def test_run_records_token_usage(
    state_with_news_and_filings: TradingStateSnapshot,
) -> None:
    a = NewsAnalyst()
    result = a.run(state_with_news_and_filings)
    assert result.input_tokens == 520
    assert result.output_tokens == 140
    assert result.model_name == "claude-haiku-4-5-fixture"


def test_run_unknown_ticker_raises() -> None:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    state = TradingStateSnapshot(snapshot_id="s", ticker="UNKNOWN_TICKER", as_of=today, facts=[])
    a = NewsAnalyst()
    with pytest.raises(FileNotFoundError):
        a.run(state)
