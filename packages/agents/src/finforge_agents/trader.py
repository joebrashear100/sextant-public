"""Trader composer — turns the bull/bear debate plus scorecard into a proposal.

Reads:
- ``state.metadata["bull_case"]`` (BullCase JSON)
- ``state.metadata["bear_case"]`` (BearCase JSON)
- ``state.metadata["scorecard_run"]`` (ScorecardRun JSON)

Produces a typed `TraderProposal` with a `RecommendationDecision`.
"""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from importlib.resources import files
from pathlib import Path
from typing import Any

from finforge_core.enums import Recommendation as RecommendationDecision
from finforge_core.logging import get_logger
from finforge_core.models.agents import AgentResult
from finforge_core.models.state import TradingStateSnapshot
from pydantic import BaseModel, Field

from finforge_agents._llm import LLMClient, get_llm_client

logger = get_logger("agents.trader")

AGENT_NAME = "trader"
PROMPT_VERSION = "v1"
SYSTEM_PROMPT_FILE = "trader_v1.md"


class TraderProposal(BaseModel):
    """Typed output from the trader composer."""

    ticker: str
    decision: RecommendationDecision
    target_size_pct: float = Field(
        ge=0.0,
        le=1.0,
        description="Proposed position size as fraction of account NAV.",
    )
    rationale: str = Field(description="Why this decision and size; references bull/bear case.")
    invalidation_text: str = Field(
        description="What would invalidate this thesis (price level, event)."
    )
    confidence: float = Field(ge=0.0, le=1.0)


def _load_prompt() -> str:
    base = files("finforge_agents").joinpath("prompts")
    path = Path(str(base.joinpath(SYSTEM_PROMPT_FILE)))
    return path.read_text(encoding="utf-8")


class TraderComposer:
    """LangGraph node: produces TraderProposal from state metadata."""

    name = AGENT_NAME

    def __init__(self, llm: LLMClient | None = None) -> None:
        self._llm = llm or get_llm_client()

    def run(self, state: TradingStateSnapshot) -> AgentResult:
        started_at = datetime.now(tz=UTC)
        t0 = time.perf_counter()

        bull_case = state.metadata.get("bull_case")
        bear_case = state.metadata.get("bear_case")
        scorecard_run = state.metadata.get("scorecard_run")
        if bull_case is None or bear_case is None or scorecard_run is None:
            raise ValueError(
                "Trader requires state.metadata['bull_case'], ['bear_case'], and ['scorecard_run']."
            )

        user_msg = self._render_user_message(state.ticker, bull_case, bear_case, scorecard_run)
        system = _load_prompt()
        response, usage = self._llm.complete_typed(
            system=system,
            user=user_msg,
            agent_name=self.name,
            ticker=state.ticker,
            schema=TraderProposal,
        )

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        finished_at = datetime.now(tz=UTC)

        if not isinstance(response, TraderProposal):
            raise TypeError(f"LLM returned wrong type: {type(response).__name__}")

        result = AgentResult(
            agent_run_id=str(uuid.uuid4()),
            agent_name=self.name,
            ticker=state.ticker,
            output=response.model_dump(mode="json"),
            evidence_fact_ids=[],
            prompt_version=PROMPT_VERSION,
            model_name=usage.get("model"),
            input_tokens=int(usage.get("input_tokens") or 0),
            output_tokens=int(usage.get("output_tokens") or 0),
            cost_usd=Decimal(str(usage["cost_usd"])) if usage.get("cost_usd") else None,
            latency_ms=elapsed_ms,
            correlation_id=state.correlation_id,
            started_at=started_at,
            finished_at=finished_at,
        )
        logger.info(
            "trader_run",
            ticker=state.ticker,
            decision=response.decision.value,
            latency_ms=elapsed_ms,
        )
        return result

    def _render_user_message(
        self,
        ticker: str,
        bull_case: Any,
        bear_case: Any,
        scorecard_run: Any,
    ) -> str:
        return (
            f"Ticker: {ticker}\n\n"
            f"## Bull case\n{bull_case}\n\n"
            f"## Bear case\n{bear_case}\n\n"
            f"## Scorecard run\n{scorecard_run}\n"
        )
