"""Fundamentals analyst — reads facts, produces typed thesis output.

POC: single criterion (catalyst-rich). Reads Catalyst + Filing facts, asks the
LLM to summarize the catalyst landscape and give a thesis snippet citing
the strongest evidence.

Implements `finforge_core.protocols.Agent`.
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
from finforge_core.models.facts import Catalyst, Filing
from finforge_core.models.state import TradingStateSnapshot
from pydantic import BaseModel, Field

from finforge_agents._llm import LLMClient, get_llm_client

logger = get_logger("agents.analysts.fundamentals")

AGENT_NAME = "fundamentals"
PROMPT_VERSION = "v1"
SYSTEM_PROMPT_FILE = "fundamentals_v1.md"


class FundamentalsOutput(BaseModel):
    """Typed output from the fundamentals analyst.

    Used by the bull/bear researchers and the trader composer.
    """

    ticker: str
    headline: str = Field(description="One-sentence summary of the fundamental view.")
    catalyst_summary: str = Field(description="What catalysts are coming and when.")
    thesis_strength: float = Field(ge=0.0, le=1.0)
    cited_fact_ids: list[str] = Field(default_factory=list)


def _load_prompt() -> str:
    base = files("finforge_agents").joinpath("prompts")
    path = Path(str(base.joinpath(SYSTEM_PROMPT_FILE)))
    return path.read_text(encoding="utf-8")


class FundamentalsAnalyst:
    """LangGraph node: produces FundamentalsOutput from a state snapshot."""

    name = AGENT_NAME

    def __init__(self, llm: LLMClient | None = None) -> None:
        self._llm = llm or get_llm_client()

    def run(self, state: TradingStateSnapshot) -> AgentResult:
        started_at = datetime.now(tz=UTC)
        t0 = time.perf_counter()

        catalysts = [f for f in state.facts if isinstance(f, Catalyst)]
        filings = [f for f in state.facts if isinstance(f, Filing)]
        evidence_ids = [f.content_hash for f in catalysts + filings]

        user_msg = self._render_user_message(state.ticker, catalysts, filings)
        system = _load_prompt()
        response, usage = self._llm.complete_typed(
            system=system,
            user=user_msg,
            agent_name=self.name,
            ticker=state.ticker,
            schema=FundamentalsOutput,
        )

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        finished_at = datetime.now(tz=UTC)

        if not isinstance(response, FundamentalsOutput):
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
            "fundamentals_run",
            ticker=state.ticker,
            cited=len(evidence_ids),
            latency_ms=elapsed_ms,
        )
        return result

    def _render_user_message(
        self,
        ticker: str,
        catalysts: list[Catalyst],
        filings: list[Filing],
    ) -> str:
        cat_lines = [
            f"- {c.catalyst_type.value} on {c.expected_date or 'TBD'}: {c.notes or '(no notes)'}"
            for c in catalysts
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
            f"Catalysts ({len(catalysts)}):\n" + "\n".join(cat_lines) + "\n\n"
            f"Recent filings ({len(filings)}):\n" + "\n".join(fil_lines)
        )
