"""Technical analyst — fixture-replay tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from finforge_agents.analysts.technical import (
    AGENT_NAME,
    PROMPT_VERSION,
    TechnicalAnalyst,
    TechnicalOutput,
)
from finforge_core.models.facts import Quote
from finforge_core.models.state import TradingStateSnapshot
from finforge_core.protocols import Agent


@pytest.fixture
def state_with_quotes() -> TradingStateSnapshot:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    quotes = [
        Quote(
            ticker="MNKD",
            source="finnhub:quote",
            fetched_at=today,
            observed_at=today - timedelta(days=i),
            price=Decimal(str(5.20 + i * 0.01)),
            volume=1_000_000 + i * 10_000,
        )
        for i in range(5)
    ]
    return TradingStateSnapshot(
        snapshot_id="snap-tech-1",
        ticker="MNKD",
        as_of=today,
        facts=quotes,
        correlation_id="corr-tech",
    )


def test_agent_protocol_compliance() -> None:
    a: Agent = TechnicalAnalyst()
    assert a.name == AGENT_NAME


def test_run_produces_typed_output(state_with_quotes: TradingStateSnapshot) -> None:
    a = TechnicalAnalyst()
    result = a.run(state_with_quotes)
    assert result.agent_name == "technical"
    assert result.ticker == "MNKD"
    assert result.prompt_version == PROMPT_VERSION
    output = TechnicalOutput.model_validate(result.output)
    assert output.ticker == "MNKD"
    assert output.trend in ("up", "down", "sideways")
    assert 0.0 <= output.momentum_score <= 1.0


def test_run_records_evidence(state_with_quotes: TradingStateSnapshot) -> None:
    a = TechnicalAnalyst()
    result = a.run(state_with_quotes)
    assert len(result.evidence_fact_ids) == 5


def test_run_propagates_correlation_id(
    state_with_quotes: TradingStateSnapshot,
) -> None:
    a = TechnicalAnalyst()
    result = a.run(state_with_quotes)
    assert result.correlation_id == "corr-tech"


def test_run_records_token_usage(state_with_quotes: TradingStateSnapshot) -> None:
    a = TechnicalAnalyst()
    result = a.run(state_with_quotes)
    assert result.input_tokens == 320
    assert result.output_tokens == 80


def test_run_unknown_ticker_raises() -> None:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    state = TradingStateSnapshot(snapshot_id="s", ticker="UNKNOWN_TICKER", as_of=today, facts=[])
    a = TechnicalAnalyst()
    with pytest.raises(FileNotFoundError):
        a.run(state)
