"""Risk manager — deterministic node, runs the rules engine over a TraderProposal.

NOT an LLM agent. Reads `state.metadata["trader_proposal"]`, builds a
`ProposedAction`, evaluates every registered rule predicate, and returns a
typed `RiskOutput` listing blocking rules / warnings.

Persistence: callers may pass a `persist_check` callable that takes one
`RuleCheck` and stores it. This keeps the agents package free of a hard
dependency on `finforge_store` while still meeting the spec contract.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from finforge_core.enums import RuleSeverity, Side
from finforge_core.logging import get_logger
from finforge_core.models.actions import ProposedAction, RuleCheck
from finforge_core.models.agents import AgentResult
from finforge_core.models.state import TradingStateSnapshot
from finforge_rules.engine import RuleEngine, default_engine
from pydantic import BaseModel, Field

logger = get_logger("agents.risk_manager")

AGENT_NAME = "risk_manager"
PROMPT_VERSION = "deterministic-v1"

PersistCheck = Callable[[RuleCheck], None]


class RiskOutput(BaseModel):
    """Typed output from the risk manager."""

    ticker: str
    passed: bool
    rule_check_ids: list[str] = Field(default_factory=list)
    blocking_rules: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class RiskManager:
    """LangGraph node: evaluates the rules engine over a TraderProposal."""

    name = AGENT_NAME

    def __init__(
        self,
        engine: RuleEngine | None = None,
        persist_check: PersistCheck | None = None,
    ) -> None:
        self._engine = engine or default_engine()
        self._persist_check = persist_check

    def run(self, state: TradingStateSnapshot) -> AgentResult:
        started_at = datetime.now(tz=UTC)
        t0 = time.perf_counter()

        action = self._build_action(state)
        checks = self._engine.evaluate(state, action)

        if self._persist_check is not None:
            for check in checks:
                self._persist_check(check)

        blocking = [c.rule_id for c in checks if not c.passed and c.severity == RuleSeverity.BLOCK]
        warnings = [c.rule_id for c in checks if not c.passed and c.severity == RuleSeverity.WARN]
        passed = len(blocking) == 0

        risk_output = RiskOutput(
            ticker=state.ticker,
            passed=passed,
            rule_check_ids=[c.rule_check_id for c in checks],
            blocking_rules=blocking,
            warnings=warnings,
        )

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        finished_at = datetime.now(tz=UTC)

        result = AgentResult(
            agent_run_id=str(uuid.uuid4()),
            agent_name=self.name,
            ticker=state.ticker,
            output=risk_output.model_dump(mode="json"),
            evidence_fact_ids=[],
            prompt_version=PROMPT_VERSION,
            model_name=None,
            input_tokens=0,
            output_tokens=0,
            cost_usd=Decimal("0"),
            latency_ms=elapsed_ms,
            correlation_id=state.correlation_id,
            started_at=started_at,
            finished_at=finished_at,
        )
        logger.info(
            "risk_run",
            ticker=state.ticker,
            passed=passed,
            blocking=len(blocking),
            warnings=len(warnings),
        )
        return result

    @staticmethod
    def _build_action(state: TradingStateSnapshot) -> ProposedAction:
        proposal_raw = state.metadata.get("trader_proposal")
        if proposal_raw is None:
            raise ValueError("RiskManager requires state.metadata['trader_proposal'].")
        if not isinstance(proposal_raw, dict):
            raise TypeError("state.metadata['trader_proposal'] must be a dict.")
        proposal: dict[str, Any] = proposal_raw
        decision = str(proposal.get("decision", "hold"))
        side = _decision_to_side(decision)
        target_size_pct = proposal.get("target_size_pct")
        rationale_parts = [
            str(proposal.get("rationale", "")),
            str(proposal.get("invalidation_text", "")),
        ]
        rationale = "\n".join(p for p in rationale_parts if p)
        return ProposedAction(
            ticker=state.ticker,
            side=side,
            shares=None,
            target_size_pct=(float(target_size_pct) if target_size_pct is not None else None),
            rationale=rationale,
        )


def _decision_to_side(decision: str) -> Side:
    """Map a `RecommendationDecision` value to a `Side` for predicate input."""
    mapping = {
        "strong_buy": Side.BUY,
        "buy": Side.BUY,
        "hold": Side.HOLD,
        "trim": Side.SELL,
        "sell": Side.SELL,
        "avoid": Side.HOLD,
    }
    return mapping.get(decision, Side.HOLD)
