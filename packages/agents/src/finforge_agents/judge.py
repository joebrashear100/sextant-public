"""Judgment analyst — produces the v2.0 qualitative inputs with a recorded basis.

This is the autonomous "judge" step: given a ticker's facts it asks the LLM for
the qualitative criteria the mechanical derivation cannot supply (P, structural
floor, mispricing source, precedent/evidence/tailwind), and — critically — a
``*_basis`` string plus the fact ids it relied on for every judgment, so the
overlay it feeds the scorer is auditable. The model is instructed to abstain
(leave a field unset / score it not-earned) when the evidence is thin.

Implements ``finforge_core.protocols.Agent``.
"""

from __future__ import annotations

import json
import time
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from importlib.resources import files
from pathlib import Path
from typing import Literal

from finforge_core.logging import get_logger
from finforge_core.models.agents import AgentResult
from finforge_core.models.facts import Fact
from finforge_core.models.state import TradingStateSnapshot
from pydantic import BaseModel, Field

from finforge_agents._llm import LLMClient, get_llm_client

logger = get_logger("agents.judge")

AGENT_NAME = "judge"
PROMPT_VERSION = "v1"
SYSTEM_PROMPT_FILE = "judge_v1.md"

# Render caps: keep evidence-heavy tickers (GOOGL had 159 facts) inside a sane
# context budget while guaranteeing the substantive fields always reach the model.
_MAX_RENDERED_FACTS = 80
_MAX_PAYLOAD_CHARS = 400

# Envelope fields already rendered in the line prefix (or content-free); the
# payload column carries only the substantive fields the judgment needs.
_ENVELOPE_FIELDS = {"kind", "ticker", "source", "fetched_at", "observed_at", "payload_version"}


def _render_payload(fact: Fact) -> str:
    """Compact JSON of a fact's substantive fields (the actual evidence).

    The previous renderer emitted only ``kind | source | observed`` metadata,
    which starved the judge into permanent abstention (p=0.5 across the board)
    and made ``cited_fact_ids`` unfillable.
    """
    payload = fact.model_dump(mode="json", exclude=_ENVELOPE_FIELDS, exclude_none=True)
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    if len(text) > _MAX_PAYLOAD_CHARS:
        text = text[: _MAX_PAYLOAD_CHARS - 1] + "…"
    return text


class AsymmetricJudgment(BaseModel):
    """LLM-produced qualitative inputs for the v2.0 scorecard, each with a basis."""

    ticker: str
    p_favorable: float = Field(ge=0.0, le=1.0)
    p_basis: str = Field(description="What evidence supports this probability.")
    structural_floor_pct: float | None = Field(default=None, ge=0.0)
    floor_basis: str = ""
    upside_to_target_pct: float | None = Field(
        default=None,
        ge=0.0,
        description=(
            "Favorable-case gain from the current price to the catalyst target, "
            "as a fraction (0.40 = +40%). Unset if the facts do not support a "
            "magnitude."
        ),
    )
    upside_basis: str = ""
    mispricing_source: Literal["unrelated", "connected", "none"] = "none"
    has_independent_precedent: bool = False
    has_primary_evidence: bool = False
    has_secondary_evidence: bool = False
    has_institutional_tailwind: bool = False
    cited_fact_ids: list[str] = Field(default_factory=list)


# The overlay keys this judgment contributes (must match AsymmetricInputs fields).
OVERLAY_FIELDS = (
    "p_favorable",
    "structural_floor_pct",
    "upside_to_target_pct",
    "mispricing_source",
    "has_independent_precedent",
    "has_primary_evidence",
    "has_secondary_evidence",
    "has_institutional_tailwind",
)


def _load_prompt(prompt_file: str) -> str:
    base = files("finforge_agents").joinpath("prompts")
    return Path(str(base.joinpath(prompt_file))).read_text(encoding="utf-8")


def _version_of(prompt_file: str) -> str:
    """Derive the recorded prompt_version from the file (judge_m_and_a_v1.md -> m_and_a_v1)."""
    return prompt_file.removeprefix("judge_").removesuffix(".md")


class JudgmentAnalyst:
    """Produces an AsymmetricJudgment from a state snapshot.

    ``prompt_file`` selects the per-track judge prompt (the orchestration layer
    passes the track's ``TrackConfig.judge_prompt_file``); it defaults to the
    biotech prompt so existing callers are unchanged.
    """

    name = AGENT_NAME

    def __init__(
        self, llm: LLMClient | None = None, *, prompt_file: str = SYSTEM_PROMPT_FILE
    ) -> None:
        self._llm = llm or get_llm_client()
        self._prompt_file = prompt_file
        self._prompt_version = _version_of(prompt_file)

    def run(self, state: TradingStateSnapshot) -> AgentResult:
        started_at = datetime.now(tz=UTC)
        t0 = time.perf_counter()

        evidence_ids = [f.content_hash for f in state.facts]
        user_msg = self._render_user_message(state)
        response, usage = self._llm.complete_typed(
            system=_load_prompt(self._prompt_file),
            user=user_msg,
            agent_name=self.name,
            ticker=state.ticker,
            schema=AsymmetricJudgment,
        )
        if not isinstance(response, AsymmetricJudgment):
            raise TypeError(f"LLM returned wrong type: {type(response).__name__}")

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        result = AgentResult(
            agent_run_id=str(uuid.uuid4()),
            agent_name=self.name,
            ticker=state.ticker,
            output=response.model_dump(mode="json"),
            evidence_fact_ids=evidence_ids,
            prompt_version=self._prompt_version,
            model_name=usage.get("model"),
            input_tokens=int(usage.get("input_tokens") or 0),
            output_tokens=int(usage.get("output_tokens") or 0),
            cost_usd=Decimal(str(usage["cost_usd"])) if usage.get("cost_usd") else None,
            latency_ms=elapsed_ms,
            correlation_id=state.correlation_id,
            started_at=started_at,
            finished_at=datetime.now(tz=UTC),
        )
        logger.info("judge_run", ticker=state.ticker, p=response.p_favorable)
        return result

    def _render_user_message(self, state: TradingStateSnapshot) -> str:
        # Catalysts first (they anchor the whole judgment), then newest-first, so
        # the substantive facts survive the render cap on evidence-heavy tickers.
        ordered = sorted(
            state.facts,
            key=lambda f: (f.kind.value != "catalyst", -f.observed_at.timestamp()),
        )
        rendered = ordered[:_MAX_RENDERED_FACTS]
        omitted = len(ordered) - len(rendered)
        lines = [
            f"{f.content_hash[:16]} | {f.kind.value} | {f.source} | "
            f"observed {f.observed_at.date()} | {_render_payload(f)}"
            for f in rendered
        ]
        if omitted > 0:
            lines.append(f"(+{omitted} older fact(s) omitted)")
        return (
            f"Ticker: {state.ticker}\n\n"
            f"Facts ({len(state.facts)}), one per line as "
            "`fact_id | kind | source | observed | payload`:\n" + "\n".join(lines) + "\n\n"
            "Judge the qualitative v2.0 criteria. Cite the fact ids (first column) you "
            "relied on; abstain (leave unset / false) when the evidence is thin."
        )
