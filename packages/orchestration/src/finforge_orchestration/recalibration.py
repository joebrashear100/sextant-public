"""Self-tuned probability priors — the "instincts" half of the learning loop.

The scorecard's base P(favorable) has historically come only from static
literature CSVs (``fda_base_rates.csv`` and friends). Those are cited but
unvalidated priors that never move. This module LEARNS a prior per catalyst type
from the framework's own graded outcomes, and it does so automatically on every
``finforge reconcile``.

**Design — Bayesian shrinkage with a min-sample guard (deliberately NOT k/n).**
Per catalyst type, with ``n`` resolved outcomes (favorable + unfavorable) of
which ``k`` were favorable::

    posterior_p = (prior_mean * K + k) / (K + n)

where ``K`` (:data:`PSEUDO_STRENGTH`) is a pseudo-count that keeps the estimate
pinned near the curated ``prior_mean`` anchor until real evidence accrues, and
``prior_mean`` is a shrink-toward anchor for that catalyst type. A learned prior
is only published/used once ``n >= MIN_SAMPLE``. Rationale: at low ``n`` the raw
win rate is noise (3-for-3 is not P=1.0); shrinkage plus the gate keep the prior
honest and let it self-sharpen toward the empirical rate as outcomes pile up.

The write side is fail-soft per catalyst type (one malformed row never aborts
the run) and idempotent (it recomputes the whole cache from ``order_outcomes``
every call).
"""

from __future__ import annotations

from datetime import datetime

from finforge_core.logging import get_logger
from finforge_store.db import EvidenceStore
from finforge_store.queries.hypotheses import resolved_outcomes_by_structure_feature
from finforge_store.queries.learned_priors import resolved_outcomes_by_catalyst_type
from finforge_store.writers.hypotheses import upsert_structure_edge
from finforge_store.writers.learned_priors import upsert_learned_prior
from pydantic import BaseModel, ConfigDict, Field

logger = get_logger("orchestration.recalibration")

# Publish a learned prior only after this many resolved outcomes for the type.
MIN_SAMPLE = 5
# Pseudo-count strength K: how many "virtual" outcomes the anchor is worth. At
# n == K the posterior sits halfway between the anchor and the empirical rate.
PSEUDO_STRENGTH = 20.0

# Curated shrink-toward anchors, keyed by the EXACT string form persisted in
# ``order_outcomes.catalyst_type`` — i.e. the ``CatalystType`` StrEnum ``.value``
# (a Catalyst fact serializes via ``model_dump(mode="json")`` to its value, which
# is what flows through BinaryCatalyst -> order_prediction -> order_outcomes).
# These are deliberately literature-informed starting points, not the literature
# CSVs themselves; the posterior migrates off them as graded outcomes accrue.
# Types with no entry shrink toward the neutral 0.5 default.
_PRIOR_MEAN: dict[str, float] = {
    "merger_close": 0.85,  # definitive-deal close: high base rate once signed
    "tender_offer": 0.85,  # tender arbitrage: same regime as merger close
    "pdufa": 0.55,  # FDA approval decisions: roughly coin-flip-plus
    "fda_advcom": 0.60,  # AdCom votes skew slightly positive
    "trial_readout": 0.50,  # pivotal readouts: genuinely uncertain
    "index_inclusion": 0.90,  # confirmed index adds almost always execute
    "spinoff": 0.70,  # announced separations usually complete
    "bankruptcy_emergence": 0.40,  # emergence is hard; equity often impaired
}
_DEFAULT_PRIOR_MEAN = 0.5

# Structure features are heterogeneous (gates, edge sources, catalyst tags), so
# there is no per-feature literature anchor — every feature shrinks toward the
# neutral 0.5 until its own graded outcomes move it. Same gate + strength as the
# catalyst-type tuner so the two learners behave consistently.
_STRUCTURE_ANCHOR = 0.5


def _posterior(prior_mean: float, n: int, k: int) -> float:
    """Bayesian-shrunk favorable probability: ``(prior_mean*K + k) / (K + n)``."""
    return (prior_mean * PSEUDO_STRENGTH + k) / (PSEUDO_STRENGTH + n)


class PublishedPrior(BaseModel):
    """One catalyst type whose learned prior was (re)published this run."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    catalyst_type: str
    n_resolved: int
    n_favorable: int
    posterior_p: float


class SkippedPrior(BaseModel):
    """One catalyst type held below the min-sample gate (no row written)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    catalyst_type: str
    n_resolved: int
    n_favorable: int


class RecalibrationReport(BaseModel):
    """Result of one recalibration pass over graded ``order_outcomes``."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_at: str
    published: list[PublishedPrior] = Field(default_factory=list)
    skipped_below_sample: list[SkippedPrior] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


def recalibrate_priors(store: EvidenceStore, *, now: datetime) -> RecalibrationReport:
    """Recompute the learned-prior cache from graded outcomes. Idempotent, fail-soft.

    For each ``(catalyst_type, n, k)`` grouped from resolved outcomes: skip (and
    record) types below :data:`MIN_SAMPLE`; otherwise shrink the empirical rate
    toward the type's anchor and upsert the posterior. Each type is wrapped in
    its own ``try`` so a single bad row cannot abort the whole pass.
    """
    now_iso = now.isoformat()
    published: list[PublishedPrior] = []
    skipped: list[SkippedPrior] = []
    errors: list[str] = []

    for catalyst_type, n_resolved, n_favorable in resolved_outcomes_by_catalyst_type(store):
        try:
            if n_resolved < MIN_SAMPLE:
                skipped.append(
                    SkippedPrior(
                        catalyst_type=catalyst_type,
                        n_resolved=n_resolved,
                        n_favorable=n_favorable,
                    )
                )
                continue
            prior_mean = _PRIOR_MEAN.get(catalyst_type, _DEFAULT_PRIOR_MEAN)
            posterior_p = _posterior(prior_mean, n_resolved, n_favorable)
            upsert_learned_prior(
                store,
                catalyst_type=catalyst_type,
                n_resolved=n_resolved,
                n_favorable=n_favorable,
                prior_mean=prior_mean,
                posterior_p=posterior_p,
                updated_at=now_iso,
            )
            published.append(
                PublishedPrior(
                    catalyst_type=catalyst_type,
                    n_resolved=n_resolved,
                    n_favorable=n_favorable,
                    posterior_p=posterior_p,
                )
            )
        except Exception as exc:  # fail-soft: one bad type never kills the run
            logger.warning("recalibrate_prior_failed", catalyst_type=catalyst_type, error=str(exc))
            errors.append(f"{catalyst_type}: {exc}")

    logger.info(
        "priors_recalibrated",
        published=len(published),
        skipped=len(skipped),
        errors=len(errors),
    )
    return RecalibrationReport(
        run_at=now_iso,
        published=published,
        skipped_below_sample=skipped,
        errors=errors,
    )


class PublishedStructureEdge(BaseModel):
    """One structure feature whose learned edge was (re)published this run."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    feature: str
    n_resolved: int
    n_favorable: int
    posterior_p: float


class StructureEdgeReport(BaseModel):
    """Result of one structure-edge recalibration pass (Level 3 meta-learning)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_at: str
    published: list[PublishedStructureEdge] = Field(default_factory=list)
    skipped_below_sample: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


def recalibrate_structure_edge(store: EvidenceStore, *, now: datetime) -> StructureEdgeReport:
    """Recompute the learned edge PER structure feature from graded outcomes.

    Level 3 of the meta generator: instead of learning only ``P(favorable)`` per
    catalyst type, this learns it per structure *feature* (``floor_gated``,
    ``insider_confirmed``, ``edge:mispricing_connected`` ...) by crediting every
    graded outcome to each feature of the hypothesis that produced it. Same
    Bayesian shrinkage and min-sample gate as :func:`recalibrate_priors`, shrinking
    toward the neutral :data:`_STRUCTURE_ANCHOR`. Idempotent (recomputes the whole
    cache) and fail-soft per feature. The generator reads the published rows to
    bias which structures it proposes next.
    """
    now_iso = now.isoformat()
    published: list[PublishedStructureEdge] = []
    skipped: list[str] = []
    errors: list[str] = []

    for feature, n_resolved, n_favorable in resolved_outcomes_by_structure_feature(store):
        try:
            if n_resolved < MIN_SAMPLE:
                skipped.append(feature)
                continue
            posterior_p = _posterior(_STRUCTURE_ANCHOR, n_resolved, n_favorable)
            upsert_structure_edge(
                store,
                feature=feature,
                n_resolved=n_resolved,
                n_favorable=n_favorable,
                prior_mean=_STRUCTURE_ANCHOR,
                posterior_p=posterior_p,
                updated_at=now_iso,
            )
            published.append(
                PublishedStructureEdge(
                    feature=feature,
                    n_resolved=n_resolved,
                    n_favorable=n_favorable,
                    posterior_p=posterior_p,
                )
            )
        except Exception as exc:  # fail-soft: one bad feature never kills the run
            logger.warning("recalibrate_structure_failed", feature=feature, error=str(exc))
            errors.append(f"{feature}: {exc}")

    logger.info(
        "structure_edge_recalibrated",
        published=len(published),
        skipped=len(skipped),
        errors=len(errors),
    )
    return StructureEdgeReport(
        run_at=now_iso,
        published=published,
        skipped_below_sample=skipped,
        errors=errors,
    )
