"""Bull researcher — fixture-replay tests."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from finforge_agents.researchers.bull import (
    AGENT_NAME,
    BullCase,
    BullResearcher,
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
        snapshot_id="snap-bull-1",
        ticker="MNKD",
        as_of=today,
        facts=[],
        correlation_id="corr-bull",
        metadata={"analyst_outputs": _analyst_payload()},
    )


def test_agent_protocol_compliance() -> None:
    a: Agent = BullResearcher()
    assert a.name == AGENT_NAME


def test_run_produces_typed_output(
    state_with_analyst_outputs: TradingStateSnapshot,
) -> None:
    a = BullResearcher()
    result = a.run(state_with_analyst_outputs)
    assert result.agent_name == "bull_researcher"
    output = BullCase.model_validate(result.output)
    assert output.ticker == "MNKD"
    assert len(output.top_arguments) >= 1
    assert 0.0 <= output.confidence <= 1.0


def test_run_propagates_correlation_id(
    state_with_analyst_outputs: TradingStateSnapshot,
) -> None:
    a = BullResearcher()
    result = a.run(state_with_analyst_outputs)
    assert result.correlation_id == "corr-bull"


def test_run_records_token_usage(
    state_with_analyst_outputs: TradingStateSnapshot,
) -> None:
    a = BullResearcher()
    result = a.run(state_with_analyst_outputs)
    assert result.input_tokens == 620
    assert result.output_tokens == 180


def test_missing_analyst_outputs_uses_empty_default() -> None:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    state = TradingStateSnapshot(snapshot_id="s", ticker="MNKD", as_of=today, facts=[])
    a = BullResearcher()
    # No analyst_outputs in metadata — defaults to {} and goes to fixture
    result = a.run(state)
    assert result.ticker == "MNKD"


def test_invalid_analyst_outputs_type_raises() -> None:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    state = TradingStateSnapshot(
        snapshot_id="s",
        ticker="MNKD",
        as_of=today,
        facts=[],
        metadata={"analyst_outputs": "not-a-dict"},
    )
    a = BullResearcher()
    with pytest.raises(TypeError):
        a.run(state)
