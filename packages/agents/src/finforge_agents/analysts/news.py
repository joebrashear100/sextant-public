"""News analyst — reads NewsItem + Filing facts, surfaces material events.

Mirrors the FundamentalsAnalyst pattern.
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
from finforge_core.models.facts import Filing, NewsItem
from finforge_core.models.state import TradingStateSnapshot
from pydantic import BaseModel, Field

from finforge_agents._llm import LLMClient, get_llm_client

logger = get_logger("agents.analysts.news")

AGENT_NAME = "news"
PROMPT_VERSION = "v1"
SYSTEM_PROMPT_FILE = "news_v1.md"


class NewsOutput(BaseModel):
    """Typed output from the news analyst."""

    ticker: str
    headline: str = Field(description="One-sentence summary of the news landscape.")
    material_events_summary: str = Field(
        description="What materially happened in the news/filings window."
    )
    surprises_count: int = Field(
        ge=0,
        description="Number of items considered surprising vs. baseline expectations.",
    )
    cited_fact_ids: list[str] = Field(default_factory=list)


def _load_prompt() -> str:
    base = files("finforge_agents").joinpath("prompts")
    path = Path(str(base.joinpath(SYSTEM_PROMPT_FILE)))
    return path.read_text(encoding="utf-8")


class NewsAnalyst:
    """LangGraph node: produces NewsOutput from a state snapshot."""

    name = AGENT_NAME

    def __init__(self, llm: LLMClient | None = None) -> None:
        self._llm = llm or get_llm_client()

    def run(self, state: TradingStateSnapshot) -> AgentResult:
        started_at = datetime.now(tz=UTC)
        t0 = time.perf_counter()

        news = [f for f in state.facts if isinstance(f, NewsItem)]
        filings = [f for f in state.facts if isinstance(f, Filing)]
        evidence_ids = [f.content_hash for f in news + filings]

        user_msg = self._render_user_message(state.ticker, news, filings)
        system = _load_prompt()
        response, usage = self._llm.complete_typed(
            system=system,
            user=user_msg,
            agent_name=self.name,
            ticker=state.ticker,
            schema=NewsOutput,
        )

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        finished_at = datetime.now(tz=UTC)

        if not isinstance(response, NewsOutput):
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
            "news_run",
            ticker=state.ticker,
            cited=len(evidence_ids),
            latency_ms=elapsed_ms,
        )
        return result

    def _render_user_message(
        self,
        ticker: str,
        news: list[NewsItem],
        filings: list[Filing],
    ) -> str:
        news_lines = [
            f"- [{n.publisher}] {n.headline} (observed {n.observed_at.date()})" for n in news
        ]
        fil_lines = [
            (
                f"- {f.form_type} ({f.accession_number}) "
                f"filed {f.filed_at.date()}: {f.summary or '(no summary)'}"
            )
            for f in filings
        ]
        return (
            f"Ticker: {ticker}\n\n"
            f"News items ({len(news)}):\n" + "\n".join(news_lines) + "\n\n"
            f"Recent filings ({len(filings)}):\n" + "\n".join(fil_lines)
        )
