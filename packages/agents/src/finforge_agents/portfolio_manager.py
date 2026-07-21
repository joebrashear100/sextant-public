"""Portfolio manager — book-level checks (concentration, correlation, drawdown).

Deterministic node. Reads `state.positions` and `state.metadata["trader_proposal"]`
to produce a `PortfolioOutput`.

Correlation and drawdown are stubs; the concentration check is real and uses
the proposal's `target_size_pct` plus the existing position sizes.
"""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from finforge_core.logging import get_logger
from finforge_core.models.agents import AgentResult
from finforge_core.models.state import TradingStateSnapshot
from pydantic import BaseModel, Field

logger = get_logger("agents.portfolio_manager")

AGENT_NAME = "portfolio_manager"
PROMPT_VERSION = "deterministic-v1"

DEFAULT_CONCENTRATION_THRESHOLD_PCT = 0.05
DEFAULT_TOTAL_BOOK_THRESHOLD_PCT = 0.95


class PortfolioOutput(BaseModel):
    """Typed output from the portfolio manager."""

    ticker: str
    passed: bool
    concentration_warning: bool = Field(
        default=False,
        description="True if proposed sizing would push the position over threshold.",
    )
    notes: list[str] = Field(default_factory=list)


class PortfolioManager:
    """LangGraph node: book-level checks against a TraderProposal."""

    name = AGENT_NAME

    def __init__(
        self,
        concentration_threshold_pct: float = DEFAULT_CONCENTRATION_THRESHOLD_PCT,
        total_book_threshold_pct: float = DEFAULT_TOTAL_BOOK_THRESHOLD_PCT,
    ) -> None:
        if concentration_threshold_pct <= 0.0 or concentration_threshold_pct > 1.0:
            raise ValueError("concentration_threshold_pct must be in (0.0, 1.0]")
        if total_book_threshold_pct <= 0.0 or total_book_threshold_pct > 1.0:
            raise ValueError("total_book_threshold_pct must be in (0.0, 1.0]")
        self._concentration_threshold_pct = concentration_threshold_pct
        self._total_book_threshold_pct = total_book_threshold_pct

    def run(self, state: TradingStateSnapshot) -> AgentResult:
        started_at = datetime.now(tz=UTC)
        t0 = time.perf_counter()

        proposal = self._read_proposal(state)
        target_size_pct = proposal.get("target_size_pct")

        notes: list[str] = []
        concentration_warning = False
        passed = True

        if target_size_pct is None:
            notes.append("Proposal has no target_size_pct; concentration check skipped.")
        else:
            target_pct = float(target_size_pct)
            if target_pct > self._concentration_threshold_pct:
                concentration_warning = True
                passed = False
                notes.append(
                    f"Position {state.ticker} would be {target_pct:.1%} of NAV "
                    f"(> {self._concentration_threshold_pct:.1%} threshold)."
                )

        # Aggregate book check.
        book_pct = sum(
            (p.current_size_pct or 0.0)
            for p in state.positions
            if p.ticker.upper() != state.ticker.upper()
        ) + float(target_size_pct or 0.0)
        if book_pct > self._total_book_threshold_pct:
            notes.append(
                f"Total book exposure would reach {book_pct:.1%} "
                f"(> {self._total_book_threshold_pct:.1%} guardrail)."
            )
            passed = False

        # Stubs.
        notes.append("Correlation check: stub (always pass).")
        notes.append("Drawdown check: stub (always pass).")

        portfolio_output = PortfolioOutput(
            ticker=state.ticker,
            passed=passed,
            concentration_warning=concentration_warning,
            notes=notes,
        )

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        finished_at = datetime.now(tz=UTC)

        result = AgentResult(
            agent_run_id=str(uuid.uuid4()),
            agent_name=self.name,
            ticker=state.ticker,
            output=portfolio_output.model_dump(mode="json"),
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
            "portfolio_run",
            ticker=state.ticker,
            passed=passed,
            concentration_warning=concentration_warning,
        )
        return result

    @staticmethod
    def _read_proposal(state: TradingStateSnapshot) -> dict[str, Any]:
        proposal_raw = state.metadata.get("trader_proposal")
        if proposal_raw is None:
            raise ValueError("PortfolioManager requires state.metadata['trader_proposal'].")
        if not isinstance(proposal_raw, dict):
            raise TypeError("state.metadata['trader_proposal'] must be a dict.")
        proposal: dict[str, Any] = proposal_raw
        return proposal
