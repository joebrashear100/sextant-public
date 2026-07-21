"""Portfolio manager — deterministic book-level checks."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from finforge_agents.portfolio_manager import PortfolioManager, PortfolioOutput
from finforge_core.models.portfolio import Position
from finforge_core.models.state import TradingStateSnapshot
from finforge_core.protocols import Agent


def _proposal(target_size_pct: float | None = 0.03) -> dict[str, object]:
    return {
        "ticker": "MNKD",
        "decision": "buy",
        "target_size_pct": target_size_pct,
        "rationale": "thesis",
        "invalidation_text": "stop at 4.50",
        "confidence": 0.6,
    }


@pytest.fixture
def state_modest_proposal() -> TradingStateSnapshot:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    return TradingStateSnapshot(
        snapshot_id="snap-pm-1",
        ticker="MNKD",
        as_of=today,
        facts=[],
        positions=[
            Position(
                ticker="VOO",
                name="Vanguard S&P 500",
                entry_date=date(2024, 1, 1),
                cost_basis=Decimal("400"),
                current_size_pct=0.40,
            ),
        ],
        correlation_id="corr-pm",
        metadata={"trader_proposal": _proposal()},
    )


def test_agent_protocol_compliance() -> None:
    a: Agent = PortfolioManager()
    assert a.name == "portfolio_manager"


def test_modest_proposal_passes(state_modest_proposal: TradingStateSnapshot) -> None:
    pm = PortfolioManager()
    result = pm.run(state_modest_proposal)
    output = PortfolioOutput.model_validate(result.output)
    assert output.passed is True
    assert output.concentration_warning is False


def test_oversized_proposal_warns_and_fails() -> None:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    state = TradingStateSnapshot(
        snapshot_id="s",
        ticker="MNKD",
        as_of=today,
        facts=[],
        metadata={"trader_proposal": _proposal(target_size_pct=0.20)},
    )
    pm = PortfolioManager()
    result = pm.run(state)
    output = PortfolioOutput.model_validate(result.output)
    assert output.passed is False
    assert output.concentration_warning is True


def test_total_book_threshold_triggers_fail() -> None:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    state = TradingStateSnapshot(
        snapshot_id="s",
        ticker="MNKD",
        as_of=today,
        facts=[],
        positions=[
            Position(
                ticker="OTHER",
                current_size_pct=0.97,
            )
        ],
        metadata={"trader_proposal": _proposal(target_size_pct=0.01)},
    )
    pm = PortfolioManager()
    result = pm.run(state)
    output = PortfolioOutput.model_validate(result.output)
    assert output.passed is False
    assert any("book exposure" in n for n in output.notes)


def test_no_target_size_skips_concentration() -> None:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    state = TradingStateSnapshot(
        snapshot_id="s",
        ticker="MNKD",
        as_of=today,
        facts=[],
        metadata={"trader_proposal": _proposal(target_size_pct=None)},
    )
    pm = PortfolioManager()
    result = pm.run(state)
    output = PortfolioOutput.model_validate(result.output)
    assert output.passed is True
    assert any("skipped" in n for n in output.notes)


def test_missing_proposal_raises() -> None:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    state = TradingStateSnapshot(snapshot_id="s", ticker="MNKD", as_of=today, facts=[], metadata={})
    pm = PortfolioManager()
    with pytest.raises(ValueError, match="trader_proposal"):
        pm.run(state)


def test_invalid_proposal_type_raises() -> None:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    state = TradingStateSnapshot(
        snapshot_id="s",
        ticker="MNKD",
        as_of=today,
        facts=[],
        metadata={"trader_proposal": [1, 2, 3]},
    )
    pm = PortfolioManager()
    with pytest.raises(TypeError):
        pm.run(state)


def test_invalid_threshold_construction() -> None:
    with pytest.raises(ValueError):
        PortfolioManager(concentration_threshold_pct=0.0)
    with pytest.raises(ValueError):
        PortfolioManager(total_book_threshold_pct=2.0)


def test_correlation_id_propagated(
    state_modest_proposal: TradingStateSnapshot,
) -> None:
    pm = PortfolioManager()
    result = pm.run(state_modest_proposal)
    assert result.correlation_id == "corr-pm"
