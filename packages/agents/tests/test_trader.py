"""Trader composer — fixture-replay tests."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from finforge_agents.trader import (
    AGENT_NAME,
    TraderComposer,
    TraderProposal,
)
from finforge_core.enums import Recommendation as RecommendationDecision
from finforge_core.models.state import TradingStateSnapshot
from finforge_core.protocols import Agent


def _bull() -> dict[str, Any]:
    return {"ticker": "MNKD", "target_upside_pct": 0.45, "confidence": 0.6}


def _bear() -> dict[str, Any]:
    return {"ticker": "MNKD", "downside_risk_pct": 0.4, "confidence": 0.55}


def _scorecard() -> dict[str, Any]:
    return {
        "scorecard_run_id": "sc-1",
        "ticker": "MNKD",
        "aggregate_score": 0.55,
    }


@pytest.fixture
def state_with_debate() -> TradingStateSnapshot:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    return TradingStateSnapshot(
        snapshot_id="snap-trader-1",
        ticker="MNKD",
        as_of=today,
        facts=[],
        correlation_id="corr-trader",
        metadata={
            "bull_case": _bull(),
            "bear_case": _bear(),
            "scorecard_run": _scorecard(),
        },
    )


def test_agent_protocol_compliance() -> None:
    a: Agent = TraderComposer()
    assert a.name == AGENT_NAME


def test_run_produces_typed_output(
    state_with_debate: TradingStateSnapshot,
) -> None:
    a = TraderComposer()
    result = a.run(state_with_debate)
    assert result.agent_name == "trader"
    output = TraderProposal.model_validate(result.output)
    assert output.ticker == "MNKD"
    assert isinstance(output.decision, RecommendationDecision)
    assert 0.0 <= output.target_size_pct <= 1.0
    assert "invalidation" in output.invalidation_text.lower()


def test_run_propagates_correlation_id(
    state_with_debate: TradingStateSnapshot,
) -> None:
    a = TraderComposer()
    result = a.run(state_with_debate)
    assert result.correlation_id == "corr-trader"


def test_run_records_token_usage(
    state_with_debate: TradingStateSnapshot,
) -> None:
    a = TraderComposer()
    result = a.run(state_with_debate)
    assert result.input_tokens == 780
    assert result.output_tokens == 220


def test_missing_metadata_raises() -> None:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    state = TradingStateSnapshot(
        snapshot_id="s",
        ticker="MNKD",
        as_of=today,
        facts=[],
        metadata={},
    )
    a = TraderComposer()
    with pytest.raises(ValueError, match="bull_case"):
        a.run(state)


def test_missing_fixture_raises() -> None:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    state = TradingStateSnapshot(
        snapshot_id="s",
        ticker="UNKNOWN_TICKER",
        as_of=today,
        facts=[],
        metadata={
            "bull_case": _bull(),
            "bear_case": _bear(),
            "scorecard_run": _scorecard(),
        },
    )
    a = TraderComposer()
    with pytest.raises(FileNotFoundError):
        a.run(state)
