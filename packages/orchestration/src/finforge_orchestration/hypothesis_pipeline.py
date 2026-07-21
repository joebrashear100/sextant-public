"""Generate -> compile -> persist: the meta generator's write path.

Ties the three levels into one call the CLI can drive:

1. read the Level-3 ``feature_edge_weights`` from the store (what has paid),
2. ask the Level-2 :class:`HypothesisProposer` for a batch biased by those weights,
3. Level-2 compile each proposal (dropping any the engines could not run), and
4. persist every compiled hypothesis (structure + route + provenance) so it can be
   deployed and, once graded, fed back into Level-3 meta-learning.

Kept in orchestration because it is the only layer allowed to touch both agents
(the proposer) and the store (weights + persistence); agents and store stay
mutually ignorant. Pure orchestration otherwise — the LLM call is injected via the
proposer, so ``FINFORGE_FIXTURE_MODE=1`` keeps it hermetic.
"""

from __future__ import annotations

from datetime import datetime

from finforge_agents.hypothesis_proposer import HypothesisProposer
from finforge_core.logging import get_logger
from finforge_core.models.hypothesis import Hypothesis
from finforge_store.db import EvidenceStore
from finforge_store.queries.hypotheses import feature_edge_weights
from finforge_store.writers.hypotheses import upsert_hypothesis
from pydantic import BaseModel, ConfigDict, Field

from finforge_orchestration.hypothesis_compiler import (
    HypothesisCompileError,
    compile_hypothesis,
)

logger = get_logger("orchestration.hypothesis_pipeline")


class PersistedHypothesis(BaseModel):
    """One hypothesis that compiled cleanly and was persisted this run."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    hypothesis_id: str
    name: str
    route: str
    structure_features: tuple[str, ...]


class GenerationReport(BaseModel):
    """Result of one generate -> compile -> persist pass."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_at: str
    proposed: int
    persisted: list[PersistedHypothesis] = Field(default_factory=list)
    compile_errors: list[str] = Field(default_factory=list)


def generate_hypotheses(
    store: EvidenceStore,
    proposer: HypothesisProposer,
    *,
    now: datetime,
    n: int = 8,
    generation: int = 0,
) -> GenerationReport:
    """Propose, compile, and persist a batch of hypotheses biased by learned edge.

    Compile failures are recorded (not raised) so one malformed proposal never
    aborts the batch. Persistence is idempotent on ``hypothesis_id``, so re-runs
    refresh rather than duplicate.
    """
    weights = feature_edge_weights(store)
    hypotheses, _provenance = proposer.propose(feature_weights=weights, n=n, generation=generation)
    now_iso = now.isoformat()
    persisted: list[PersistedHypothesis] = []
    compile_errors: list[str] = []

    for hypothesis in hypotheses:
        record = _compile_and_persist(store, hypothesis, now_iso=now_iso)
        if isinstance(record, str):
            compile_errors.append(record)
        else:
            persisted.append(record)

    logger.info(
        "hypotheses_generated",
        proposed=len(hypotheses),
        persisted=len(persisted),
        compile_errors=len(compile_errors),
    )
    return GenerationReport(
        run_at=now_iso,
        proposed=len(hypotheses),
        persisted=persisted,
        compile_errors=compile_errors,
    )


def _compile_and_persist(
    store: EvidenceStore, hypothesis: Hypothesis, *, now_iso: str
) -> PersistedHypothesis | str:
    """Compile one hypothesis and persist it, or return an error string on failure."""
    try:
        compiled = compile_hypothesis(hypothesis)
    except HypothesisCompileError as exc:
        return f"{hypothesis.name}: {exc}"
    upsert_hypothesis(
        store,
        hypothesis_id=hypothesis.hypothesis_id,
        name=hypothesis.name,
        thesis=hypothesis.thesis,
        edge_source=hypothesis.edge_source.value,
        catalyst_gated=hypothesis.catalyst_gated,
        origin=hypothesis.origin.value,
        generation=hypothesis.generation,
        parent_id=hypothesis.parent_id,
        structure_features=hypothesis.structure_features,
        route=compiled.route,
        created_at=now_iso,
    )
    return PersistedHypothesis(
        hypothesis_id=hypothesis.hypothesis_id,
        name=hypothesis.name,
        route=compiled.route,
        structure_features=hypothesis.structure_features,
    )
