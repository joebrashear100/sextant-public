"""Bull researcher — argues the upside case from the four analyst outputs.

Reads the analyst outputs from `state.metadata["analyst_outputs"]`. Produces
a typed BullCase. Mirrors the LLM-fixture pattern from the analysts.
"""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from importlib.resources import files
from pathlib import Path
from typing import Any

from finforge_core.logging import get_logger
from finforge_core.models.agents import AgentResult
from finforge_core.models.state import TradingStateSnapshot
from pydantic import BaseModel, Field

from finforge_agents._llm import LLMClient, get_llm_client

logger = get_logger("agents.researchers.bull")

AGENT_NAME = "bull_researcher"
PROMPT_VERSION = "v1"
SYSTEM_PROMPT_FILE = "bull_researcher_v1.md"


class BullCase(BaseModel):
    """Typed output from the bull researcher."""

    ticker: str
    top_arguments: list[str] = Field(
        default_factory=list,
        description="Ranked bullish arguments, strongest first.",
    )
    target_upside_pct: float = Field(description="Estimated upside, e.g. 0.35 = +35%.")
    confidence: float = Field(ge=0.0, le=1.0)
    cites_analyst_findings: list[str] = Field(
        default_factory=list,
        description="Names of analyst outputs cited (e.g. 'fundamentals', 'sentiment').",
    )


def _load_prompt() -> str:
    base = files("finforge_agents").joinpath("prompts")
    path = Path(str(base.joinpath(SYSTEM_PROMPT_FILE)))
    return path.read_text(encoding="utf-8")


class BullResearcher:
    """LangGraph node: produces BullCase from analyst outputs in state metadata."""

    name = AGENT_NAME

    def __init__(self, llm: LLMClient | None = None) -> None:
        self._llm = llm or get_llm_client()

    def run(self, state: TradingStateSnapshot) -> AgentResult:
        started_at = datetime.now(tz=UTC)
        t0 = time.perf_counter()

        analyst_outputs = state.metadata.get("analyst_outputs", {})
        if not isinstance(analyst_outputs, dict):
            raise TypeError("state.metadata['analyst_outputs'] must be a dict.")

        user_msg = self._render_user_message(state.ticker, analyst_outputs)
        system = _load_prompt()
        response, usage = self._llm.complete_typed(
            system=system,
            user=user_msg,
            agent_name=self.name,
            ticker=state.ticker,
            schema=BullCase,
        )

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        finished_at = datetime.now(tz=UTC)

        if not isinstance(response, BullCase):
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
            "bull_run",
            ticker=state.ticker,
            cited=len(response.cites_analyst_findings),
            latency_ms=elapsed_ms,
        )
        return result

    def _render_user_message(self, ticker: str, analyst_outputs: dict[str, Any]) -> str:
        sections = [f"Ticker: {ticker}\n"]
        for name in ("fundamentals", "sentiment", "news", "technical"):
            payload = analyst_outputs.get(name)
            if payload is None:
                sections.append(f"## {name}\n(missing)\n")
            else:
                sections.append(f"## {name}\n{payload}\n")
        return "\n".join(sections)
