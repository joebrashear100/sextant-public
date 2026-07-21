"""Technical analyst — reads Quote facts, produces trend/momentum view.

Mirrors the FundamentalsAnalyst pattern.
"""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from importlib.resources import files
from pathlib import Path
from typing import Literal

from finforge_core.logging import get_logger
from finforge_core.models.agents import AgentResult
from finforge_core.models.facts import Quote
from finforge_core.models.state import TradingStateSnapshot
from pydantic import BaseModel, Field

from finforge_agents._llm import LLMClient, get_llm_client

logger = get_logger("agents.analysts.technical")

AGENT_NAME = "technical"
PROMPT_VERSION = "v1"
SYSTEM_PROMPT_FILE = "technical_v1.md"


class TechnicalOutput(BaseModel):
    """Typed output from the technical analyst."""

    ticker: str
    trend: Literal["up", "down", "sideways"]
    momentum_score: float = Field(ge=0.0, le=1.0)
    support_level: Decimal | None = None
    resistance_level: Decimal | None = None
    cited_fact_ids: list[str] = Field(default_factory=list)


def _load_prompt() -> str:
    base = files("finforge_agents").joinpath("prompts")
    path = Path(str(base.joinpath(SYSTEM_PROMPT_FILE)))
    return path.read_text(encoding="utf-8")


class TechnicalAnalyst:
    """LangGraph node: produces TechnicalOutput from a state snapshot."""

    name = AGENT_NAME

    def __init__(self, llm: LLMClient | None = None) -> None:
        self._llm = llm or get_llm_client()

    def run(self, state: TradingStateSnapshot) -> AgentResult:
        started_at = datetime.now(tz=UTC)
        t0 = time.perf_counter()

        quotes = [f for f in state.facts if isinstance(f, Quote)]
        evidence_ids = [f.content_hash for f in quotes]

        user_msg = self._render_user_message(state.ticker, quotes)
        system = _load_prompt()
        response, usage = self._llm.complete_typed(
            system=system,
            user=user_msg,
            agent_name=self.name,
            ticker=state.ticker,
            schema=TechnicalOutput,
        )

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        finished_at = datetime.now(tz=UTC)

        if not isinstance(response, TechnicalOutput):
            raise TypeError(f"LLM returned wrong type: {type(response).__name__}")

        result = AgentResult(
            agent_run_id=str(uuid.uuid4()),
            agent_name=self.name,
            ticker=state.ticker,
            output=response.model_dump(mode="json"),
            evidence_fact_ids=evidence_ids,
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
            "technical_run",
            ticker=state.ticker,
            cited=len(evidence_ids),
            latency_ms=elapsed_ms,
        )
        return result

    def _render_user_message(self, ticker: str, quotes: list[Quote]) -> str:
        if not quotes:
            quote_block = "(no quotes)"
        else:
            sorted_quotes = sorted(quotes, key=lambda q: q.observed_at)
            lines = [
                f"- {q.observed_at.date()} {q.observed_at.time()} price={q.price}"
                f" volume={q.volume if q.volume is not None else 'n/a'}"
                for q in sorted_quotes
            ]
            quote_block = "\n".join(lines)
        return f"Ticker: {ticker}\n\nQuotes ({len(quotes)}):\n{quote_block}"
