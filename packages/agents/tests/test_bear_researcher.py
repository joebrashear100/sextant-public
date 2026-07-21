"""Bear researcher — fixture-replay tests."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from finforge_agents.researchers.bear import (
    AGENT_NAME,
    BearCase,
    BearResearcher,
)
from finforge_core.models.state import TradingStateSnapshot
from finforge_core.protocols import Agent


def _analyst_payload() -> dict[str, Any]:
    return {
        "fundamentals": {"headline": "PDUFA imminent.", "thesis_strength": 0.78},
        "sentiment": {"headline": "Mildly bullish.", "aggregate_sentiment": 0.35},
        "news": {"headline": "Clean news flow.", "surprises_count": 0},
        "technical": {"trend": "sideways", "momentum_score": 0.35},
    }


@pytest.fixture
def state_with_analyst_outputs() -> TradingStateSnapshot:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    return TradingStateSnapshot(
        snapshot_id="snap-bear-1",
        ticker="MNKD",
        as_of=today,
        facts=[],
        correlation_id="corr-bear",
        metadata={"analyst_outputs": _analyst_payload()},
    )


def test_agent_protocol_compliance() -> None:
    a: Agent = BearResearcher()
    assert a.name == AGENT_NAME


def test_run_produces_typed_output(
    state_with_analyst_outputs: TradingStateSnapshot,
) -> None:
    a = BearResearcher()
    result = a.run(state_with_analyst_outputs)
    assert result.agent_name == "bear_researcher"
    output = BearCase.model_validate(result.output)
    assert output.ticker == "MNKD"
    assert len(output.top_concerns) >= 1
    assert 0.0 <= output.confidence <= 1.0


def test_run_propagates_correlation_id(
    state_with_analyst_outputs: TradingStateSnapshot,
) -> None:
    a = BearResearcher()
    result = a.run(state_with_analyst_outputs)
    assert result.correlation_id == "corr-bear"


def test_run_records_token_usage(
    state_with_analyst_outputs: TradingStateSnapshot,
) -> None:
    a = BearResearcher()
    result = a.run(state_with_analyst_outputs)
    assert result.input_tokens == 615
    assert result.output_tokens == 195


def test_invalid_analyst_outputs_type_raises() -> None:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    state = TradingStateSnapshot(
        snapshot_id="s",
        ticker="MNKD",
        as_of=today,
        facts=[],
        metadata={"analyst_outputs": ["not", "a", "dict"]},
    )
    a = BearResearcher()
    with pytest.raises(TypeError):
        a.run(state)


def test_missing_fixture_raises() -> None:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    state = TradingStateSnapshot(
        snapshot_id="s",
        ticker="UNKNOWN_TICKER",
        as_of=today,
        facts=[],
    )
    a = BearResearcher()
    with pytest.raises(FileNotFoundError):
        a.run(state)
