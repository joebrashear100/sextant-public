"""Sentiment analyst — reads NewsItem facts, produces aggregate sentiment view.

Mirrors the FundamentalsAnalyst pattern: typed Pydantic output, prompt template,
fixture-replayable LLM call, AgentResult envelope.
"""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from importlib.resources import files
from pathlib import Path

from finforge_core.logging import get_logger
from finforge_core.models.agents import AgentResult
from finforge_core.models.facts import NewsItem
from finforge_core.models.state import TradingStateSnapshot
from pydantic import BaseModel, Field

from finforge_agents._llm import LLMClient, get_llm_client

logger = get_logger("agents.analysts.sentiment")

AGENT_NAME = "sentiment"
PROMPT_VERSION = "v1"
SYSTEM_PROMPT_FILE = "sentiment_v1.md"


class SentimentOutput(BaseModel):
    """Typed output from the sentiment analyst."""

    ticker: str
    headline: str = Field(description="One-sentence summary of the sentiment view.")
    aggregate_sentiment: float = Field(
        ge=-1.0,
        le=1.0,
        description="Aggregate sentiment, -1.0 fully bearish to 1.0 fully bullish.",
    )
    confidence: float = Field(ge=0.0, le=1.0)
    cited_fact_ids: list[str] = Field(default_factory=list)


def _load_prompt() -> str:
    base = files("finforge_agents").joinpath("prompts")
    path = Path(str(base.joinpath(SYSTEM_PROMPT_FILE)))
    return path.read_text(encoding="utf-8")


class SentimentAnalyst:
    """LangGraph node: produces SentimentOutput from a state snapshot."""

    name = AGENT_NAME

    def __init__(self, llm: LLMClient | None = None) -> None:
        self._llm = llm or get_llm_client()

    def run(self, state: TradingStateSnapshot) -> AgentResult:
        started_at = datetime.now(tz=UTC)
        t0 = time.perf_counter()

        news = [f for f in state.facts if isinstance(f, NewsItem)]
        evidence_ids = [f.content_hash for f in news]

        user_msg = self._render_user_message(state.ticker, news)
        system = _load_prompt()
        response, usage = self._llm.complete_typed(
            system=system,
            user=user_msg,
            agent_name=self.name,
            ticker=state.ticker,
            schema=SentimentOutput,
        )

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        finished_at = datetime.now(tz=UTC)

        if not isinstance(response, SentimentOutput):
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
            "sentiment_run",
            ticker=state.ticker,
            cited=len(evidence_ids),
            latency_ms=elapsed_ms,
        )
        return result

    def _render_user_message(self, ticker: str, news: list[NewsItem]) -> str:
        if not news:
            news_block = "(no news items)"
        else:
            lines = [
                (
                    f"- [{n.publisher}] {n.headline} "
                    f"(observed {n.observed_at.date()}; "
                    f"prior_sentiment={n.sentiment if n.sentiment is not None else 'n/a'})"
                )
                for n in news
            ]
            news_block = "\n".join(lines)
        return f"Ticker: {ticker}\n\nNews items ({len(news)}):\n{news_block}"
