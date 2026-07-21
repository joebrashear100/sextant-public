"""Risk manager — deterministic rules-engine tests."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from finforge_agents.risk_manager import RiskManager, RiskOutput
from finforge_core.enums import CatalystType
from finforge_core.models.actions import RuleCheck
from finforge_core.models.facts import Catalyst
from finforge_core.models.state import TradingStateSnapshot
from finforge_core.protocols import Agent


def _proposal(
    decision: str = "buy",
    target_size_pct: float | None = 0.03,
    rationale: str = "Buying with clear invalidation criterion at 4.50.",
    invalidation: str = "Position invalidation at 4.50 stop.",
) -> dict[str, Any]:
    return {
        "ticker": "MNKD",
        "decision": decision,
        "target_size_pct": target_size_pct,
        "rationale": rationale,
        "invalidation_text": invalidation,
        "confidence": 0.6,
    }


@pytest.fixture
def state_buy_clean() -> TradingStateSnapshot:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    return TradingStateSnapshot(
        snapshot_id="snap-risk-1",
        ticker="MNKD",
        as_of=today,
        facts=[],
        correlation_id="corr-risk",
        metadata={"trader_proposal": _proposal()},
    )


def test_agent_protocol_compliance() -> None:
    a: Agent = RiskManager()
    assert a.name == "risk_manager"


def test_clean_buy_passes(state_buy_clean: TradingStateSnapshot) -> None:
    rm = RiskManager()
    result = rm.run(state_buy_clean)
    output = RiskOutput.model_validate(result.output)
    assert output.passed is True
    assert output.blocking_rules == []
    # 6 default predicates -> 6 rule_check_ids
    assert len(output.rule_check_ids) == 6


def test_sell_voo_blocks() -> None:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    state = TradingStateSnapshot(
        snapshot_id="s",
        ticker="VOO",
        as_of=today,
        facts=[],
        metadata={
            "trader_proposal": {
                "ticker": "VOO",
                "decision": "sell",
                "target_size_pct": 0.0,
                "rationale": "rebalance",
                "invalidation_text": "n/a",
                "confidence": 0.9,
            }
        },
    )
    rm = RiskManager()
    result = rm.run(state)
    output = RiskOutput.model_validate(result.output)
    assert output.passed is False
    assert "R-001" in output.blocking_rules


def test_buy_without_invalidation_blocks() -> None:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    state = TradingStateSnapshot(
        snapshot_id="s",
        ticker="MNKD",
        as_of=today,
        facts=[],
        metadata={
            "trader_proposal": {
                "ticker": "MNKD",
                "decision": "buy",
                "target_size_pct": 0.02,
                "rationale": "Looks good.",
                "invalidation_text": "",
                "confidence": 0.6,
            }
        },
    )
    rm = RiskManager()
    result = rm.run(state)
    output = RiskOutput.model_validate(result.output)
    assert output.passed is False
    assert "R-006" in output.blocking_rules


def test_buy_within_catalyst_window_blocks() -> None:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    state = TradingStateSnapshot(
        snapshot_id="s",
        ticker="MNKD",
        as_of=today,
        facts=[
            Catalyst(
                ticker="MNKD",
                source="biopharmcatalyst:scrape",
                fetched_at=today,
                observed_at=today,
                catalyst_type=CatalystType.PDUFA,
                expected_date=date(2026, 5, 18),
                binary=True,
                notes="Tyvaso DPI",
            )
        ],
        metadata={"trader_proposal": _proposal()},
    )
    rm = RiskManager()
    result = rm.run(state)
    output = RiskOutput.model_validate(result.output)
    assert output.passed is False
    assert "R-009" in output.blocking_rules


def test_concentration_warns_but_passes() -> None:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    state = TradingStateSnapshot(
        snapshot_id="s",
        ticker="MNKD",
        as_of=today,
        facts=[],
        metadata={"trader_proposal": _proposal(target_size_pct=0.10)},
    )
    rm = RiskManager()
    result = rm.run(state)
    output = RiskOutput.model_validate(result.output)
    assert output.passed is True  # warn does not block
    assert "R-002" in output.warnings


def test_persist_check_called_per_rule() -> None:
    persisted: list[RuleCheck] = []
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    state = TradingStateSnapshot(
        snapshot_id="s",
        ticker="MNKD",
        as_of=today,
        facts=[],
        metadata={"trader_proposal": _proposal()},
    )
    rm = RiskManager(persist_check=persisted.append)
    rm.run(state)
    assert len(persisted) == 6
    assert all(isinstance(r, RuleCheck) for r in persisted)


def test_missing_proposal_raises() -> None:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    state = TradingStateSnapshot(snapshot_id="s", ticker="MNKD", as_of=today, facts=[], metadata={})
    rm = RiskManager()
    with pytest.raises(ValueError, match="trader_proposal"):
        rm.run(state)


def test_invalid_proposal_type_raises() -> None:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    state = TradingStateSnapshot(
        snapshot_id="s",
        ticker="MNKD",
        as_of=today,
        facts=[],
        metadata={"trader_proposal": "not-a-dict"},
    )
    rm = RiskManager()
    with pytest.raises(TypeError):
        rm.run(state)


def test_correlation_id_propagated(state_buy_clean: TradingStateSnapshot) -> None:
    rm = RiskManager()
    result = rm.run(state_buy_clean)
    assert result.correlation_id == "corr-risk"


def test_buy_with_old_catalyst_outside_window() -> None:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    state = TradingStateSnapshot(
        snapshot_id="s",
        ticker="MNKD",
        as_of=today,
        facts=[
            Catalyst(
                ticker="MNKD",
                source="biopharmcatalyst:scrape",
                fetched_at=today,
                observed_at=today,
                catalyst_type=CatalystType.PDUFA,
                expected_date=today.date() + timedelta(days=30),
                binary=True,
                notes="Far-out catalyst",
            )
        ],
        metadata={"trader_proposal": _proposal()},
    )
    rm = RiskManager()
    result = rm.run(state)
    output = RiskOutput.model_validate(result.output)
    assert output.passed is True
