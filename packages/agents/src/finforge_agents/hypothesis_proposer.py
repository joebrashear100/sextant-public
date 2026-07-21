"""Hypothesis proposer — Level 2's generator: the LLM *invents* strategies.

The judge (``judge.py``) scores a *given* trade. The proposer runs the same
``complete_typed`` LLM seam the other way: it asks the model to emit new,
structured strategy specs — :class:`Hypothesis` objects — biased toward the
structures the Level-3 meta-learner has found to pay. This is the lift from
"human writes the strategies, machine scores them" to "machine writes and scores
its own strategies".

It is deliberately schema-first: the model returns a validated
:class:`HypothesisProposalBatch` (never free prose), and each proposal is coerced
into a canonical core :class:`Hypothesis` (``origin=llm``). Coercion is fail-soft
per proposal — a single malformed enum drops that one proposal, never the batch —
so a creative-but-slightly-wrong model reply still yields usable hypotheses.

Hermetic like every other agent: under ``FINFORGE_FIXTURE_MODE=1`` the
:class:`FixtureLLMClient` serves a canned batch (keyed by the pseudo-ticker
``MARKET``), so CI never shells out. The ``feature_weights`` context — the
meta-learner's per-structure edge — is rendered into the user prompt so the model
can steer toward what has worked; it is passed IN (not read from the store here),
keeping this agent free of any store/orchestration import.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal
from importlib.resources import files
from pathlib import Path

from finforge_core.enums import CatalystType, EdgeSource, HypothesisOrigin
from finforge_core.logging import get_logger
from finforge_core.models.agents import AgentResult
from finforge_core.models.hypothesis import Hypothesis
from pydantic import BaseModel, Field, ValidationError

from finforge_agents._llm import LLMClient, get_llm_client

logger = get_logger("agents.hypothesis_proposer")

AGENT_NAME = "hypothesis_proposer"
PROMPT_VERSION = "v1"
SYSTEM_PROMPT_FILE = "hypothesis_proposer_v1.md"
# The proposer reasons about the market, not one ticker; a stable pseudo-ticker
# keys its fixture and its (unused) per-ticker plumbing in the shared seam.
_PSEUDO_TICKER = "MARKET"


class HypothesisProposal(BaseModel):
    """One raw strategy proposal from the model (string enums; coerced downstream)."""

    name: str = Field(min_length=1, max_length=120)
    thesis: str = Field(min_length=1)
    edge_source: str = Field(description="One of the EdgeSource values.")
    catalyst_gated: bool
    catalyst_types: list[str] = Field(default_factory=list)
    min_adv_usd: float = Field(default=5_000_000.0, ge=0.0)
    require_structural_floor: bool = False
    require_insider_cluster: bool = False
    require_primary_evidence: bool = False
    require_iv_rank_extreme: bool = False
    require_unusual_options_volume: bool = False
    hold_days_min: int = Field(default=1, ge=0)
    hold_days_max: int = Field(default=180, ge=1)


class HypothesisProposalBatch(BaseModel):
    """The model's full reply: a batch of proposals to consider this round."""

    proposals: list[HypothesisProposal] = Field(default_factory=list)


def _load_prompt(prompt_file: str) -> str:
    base = files("finforge_agents").joinpath("prompts")
    return Path(str(base.joinpath(prompt_file))).read_text(encoding="utf-8")


def _to_hypothesis(proposal: HypothesisProposal, *, generation: int) -> Hypothesis | None:
    """Coerce one raw proposal into a canonical :class:`Hypothesis`, or None if invalid.

    Fail-soft: an unknown ``edge_source`` / ``catalyst_type`` string, or a spec
    pydantic rejects (e.g. inverted hold window), drops just this proposal with a
    warning so the rest of the batch survives.
    """
    try:
        edge = EdgeSource(proposal.edge_source)
        catalyst_types = tuple(CatalystType(c) for c in proposal.catalyst_types)
    except ValueError as exc:
        logger.warning("proposal_bad_enum", name=proposal.name, error=str(exc))
        return None
    try:
        return Hypothesis(
            name=proposal.name,
            thesis=proposal.thesis,
            edge_source=edge,
            catalyst_gated=proposal.catalyst_gated,
            catalyst_types=catalyst_types,
            min_adv_usd=proposal.min_adv_usd,
            require_structural_floor=proposal.require_structural_floor,
            require_insider_cluster=proposal.require_insider_cluster,
            require_primary_evidence=proposal.require_primary_evidence,
            require_iv_rank_extreme=proposal.require_iv_rank_extreme,
            require_unusual_options_volume=proposal.require_unusual_options_volume,
            hold_days_min=proposal.hold_days_min,
            hold_days_max=proposal.hold_days_max,
            origin=HypothesisOrigin.LLM,
            generation=generation,
        )
    except ValidationError as exc:
        logger.warning("proposal_invalid", name=proposal.name, error=str(exc))
        return None


class HypothesisProposer:
    """Asks the LLM for a batch of new hypotheses, biased by learned structure edge."""

    name = AGENT_NAME

    def __init__(
        self, llm: LLMClient | None = None, *, prompt_file: str = SYSTEM_PROMPT_FILE
    ) -> None:
        self._llm = llm or get_llm_client()
        self._prompt_file = prompt_file

    def propose(
        self,
        *,
        feature_weights: Mapping[str, float] | None = None,
        n: int = 8,
        generation: int = 0,
        correlation_id: str | None = None,
    ) -> tuple[list[Hypothesis], AgentResult]:
        """Return (deduped hypotheses, provenance) — at most ``n`` fresh structures.

        Proposals are coerced to canonical hypotheses and deduped by
        ``hypothesis_id`` (so a batch that keeps reinventing the same structure
        collapses). The :class:`AgentResult` carries token/cost provenance for the
        ``agent_runs`` ledger, mirroring the judge.
        """
        started_at = datetime.now(tz=UTC)
        t0 = time.perf_counter()
        user_msg = self._render_user_message(feature_weights or {}, n=n)
        response, usage = self._llm.complete_typed(
            system=_load_prompt(self._prompt_file),
            user=user_msg,
            agent_name=self.name,
            ticker=_PSEUDO_TICKER,
            schema=HypothesisProposalBatch,
        )
        if not isinstance(response, HypothesisProposalBatch):
            raise TypeError(f"LLM returned wrong type: {type(response).__name__}")

        hypotheses: list[Hypothesis] = []
        seen: set[str] = set()
        for proposal in response.proposals:
            h = _to_hypothesis(proposal, generation=generation)
            if h is None or h.hypothesis_id in seen:
                continue
            seen.add(h.hypothesis_id)
            hypotheses.append(h)
            if len(hypotheses) >= n:
                break

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        result = AgentResult(
            agent_run_id=str(uuid.uuid4()),
            agent_name=self.name,
            ticker=_PSEUDO_TICKER,
            output=response.model_dump(mode="json"),
            evidence_fact_ids=[],
            prompt_version=PROMPT_VERSION,
            model_name=usage.get("model"),
            input_tokens=int(usage.get("input_tokens") or 0),
            output_tokens=int(usage.get("output_tokens") or 0),
            cost_usd=Decimal(str(usage["cost_usd"])) if usage.get("cost_usd") else None,
            latency_ms=elapsed_ms,
            correlation_id=correlation_id,
            started_at=started_at,
            finished_at=datetime.now(tz=UTC),
        )
        logger.info("hypotheses_proposed", requested=n, produced=len(hypotheses))
        return hypotheses, result

    def _render_user_message(self, feature_weights: Mapping[str, float], *, n: int) -> str:
        edges = ", ".join(e.value for e in EdgeSource)
        catalysts = ", ".join(c.value for c in CatalystType)
        if feature_weights:
            ranked = sorted(feature_weights.items(), key=lambda kv: kv[1], reverse=True)
            learned = "\n".join(f"  {feat}: {weight:.3f}" for feat, weight in ranked)
            learned_block = (
                "Learned edge per structure feature (higher = has paid; 0.5 = neutral/unlearned). "
                "Prefer structures built from high-edge features, but you may still "
                "propose a novel low-data structure if the thesis is strong:\n" + learned
            )
        else:
            learned_block = (
                "No structure edge learned yet — propose a diverse spread so the "
                "meta-learner gets signal across many structures."
            )
        return (
            f"Propose up to {n} distinct trading hypotheses.\n\n"
            f"Valid edge_source values: {edges}.\n"
            f"Valid catalyst_types: {catalysts}.\n"
            "A catalyst_gated hypothesis MUST list at least one catalyst_type; a "
            "mechanical one MUST leave catalyst_types empty and cannot require a "
            "structural floor.\n"
            "require_iv_rank_extreme / require_unusual_options_volume are ONLY valid "
            "when edge_source is options_positioning, and an options_positioning "
            "hypothesis MUST NOT be catalyst_gated.\n\n"
            f"{learned_block}\n\n"
            "Return the HypothesisProposalBatch schema only."
        )
