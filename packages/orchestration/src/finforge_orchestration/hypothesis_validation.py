"""The scientific immune system — Phase 3: confirm edges, flag decay.

A learned posterior (ADR-0022) is NOT a verified edge. Scan many structures over
years and some clear the min-sample gate by pure luck; without multiple-testing
control, "verified" is self-deception. This module adds the discipline:

- :func:`confirm_structures` tests each structure feature's favorable rate against
  the no-edge null (p0 = 0.5) with an EXACT one-sided binomial, then applies a
  Benjamini-Hochberg false-discovery-rate correction across ALL features tested this
  pass. A feature is CONFIRMED only if it beats the null AND survives the correction.
  This is the difference between "found an edge" and "found the luckiest of N noisy
  structures". Exact binomial + BH use only stdlib ``math`` (no new dependency).
- :func:`flag_decayed_structures` marks structures whose evidence says they do NOT
  pay (favorable rate below the coin-flip null with enough sample) - a retirement
  queue the generator reads to stop proposing losers.

Both run post-reconcile off the same graded outcomes, and both REPLACE their cache
each pass (a feature no longer tested / recovered leaves no stale row).
"""

from __future__ import annotations

from datetime import datetime
from math import comb

from finforge_core.logging import get_logger
from finforge_store.db import EvidenceStore
from finforge_store.queries.hypotheses import resolved_outcomes_by_structure_feature
from finforge_store.writers.hypotheses import (
    replace_decay_flags,
    replace_structure_confirmations,
)
from pydantic import BaseModel, ConfigDict, Field

logger = get_logger("orchestration.hypothesis_validation")

# Publish a verdict only with at least this many resolved outcomes (mirrors the
# tuner's MIN_SAMPLE) - below it, no test has any power.
MIN_SAMPLE = 5
# Benjamini-Hochberg target false-discovery rate. At 0.10, at most ~10% of the
# structures we call "confirmed" are expected to be false positives.
FDR_ALPHA = 0.10
_NULL_P = 0.5  # the no-edge null: a structure with no edge wins half the time


def _binomial_sf(k: int, n: int) -> float:
    """One-sided p-value: P(X >= k | n, p=0.5) under the no-edge null (exact)."""
    if k <= 0:
        return 1.0
    tail = sum(comb(n, i) for i in range(k, n + 1))
    return tail / (2.0**n)


class StructureVerdict(BaseModel):
    """One structure feature's confirmation verdict this pass."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    feature: str
    n_resolved: int
    n_favorable: int
    p_value: float
    is_confirmed: bool
    corrected_alpha: float


class ConfirmationReport(BaseModel):
    """Result of one multiple-testing confirmation pass."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_at: str
    n_tested: int
    verdicts: list[StructureVerdict] = Field(default_factory=list)

    @property
    def confirmed(self) -> list[str]:
        return [v.feature for v in self.verdicts if v.is_confirmed]


def confirm_structures(store: EvidenceStore, *, now: datetime) -> ConfirmationReport:
    """FDR-confirm structure edges from graded outcomes. Recompute-and-replace.

    Only positive-direction features (favorable rate above the null) with
    ``n_resolved >= MIN_SAMPLE`` are tested. Benjamini-Hochberg then controls the
    false-discovery rate across the tested set: sort p-values ascending, find the
    largest rank ``i`` with ``p_(i) <= (i/m) * FDR_ALPHA``, and confirm every
    feature at or below it. A feature confirmed here has an edge that is unlikely to
    be a multiple-testing artifact.
    """
    now_iso = now.isoformat()
    # Test only positive-direction, sufficiently-sampled features.
    candidates = [
        (feature, n, k, _binomial_sf(k, n))
        for feature, n, k in resolved_outcomes_by_structure_feature(store)
        if n >= MIN_SAMPLE and (k / n) > _NULL_P
    ]
    m = len(candidates)
    # Benjamini-Hochberg: ascending p, largest rank clearing (rank/m)*alpha passes.
    ordered = sorted(candidates, key=lambda c: c[3])
    max_pass_rank = 0
    for rank, (_f, _n, _k, p) in enumerate(ordered, start=1):
        if p <= (rank / m) * FDR_ALPHA:
            max_pass_rank = rank
    confirmed_features = {ordered[i][0] for i in range(max_pass_rank)}

    verdicts: list[StructureVerdict] = []
    rows: list[tuple[str, int, int, float, bool, float, int, str]] = []
    for rank, (feature, n, k, p) in enumerate(ordered, start=1):
        corrected_alpha = (rank / m) * FDR_ALPHA
        is_confirmed = feature in confirmed_features
        verdicts.append(
            StructureVerdict(
                feature=feature,
                n_resolved=n,
                n_favorable=k,
                p_value=p,
                is_confirmed=is_confirmed,
                corrected_alpha=corrected_alpha,
            )
        )
        rows.append((feature, n, k, p, is_confirmed, corrected_alpha, m, now_iso))

    replace_structure_confirmations(store, rows)
    logger.info("structures_confirmed", tested=m, confirmed=len(confirmed_features))
    return ConfirmationReport(run_at=now_iso, n_tested=m, verdicts=verdicts)


class DecayReport(BaseModel):
    """Result of one decay/retirement pass."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_at: str
    flagged: list[str] = Field(default_factory=list)


def flag_decayed_structures(store: EvidenceStore, *, now: datetime) -> DecayReport:
    """Flag structures whose evidence says they do not pay. Recompute-and-replace.

    A feature with ``n_resolved >= MIN_SAMPLE`` whose favorable rate is below the
    no-edge null is a losing structure: the generator should stop proposing it. The
    retirement queue is rebuilt each pass, so a structure that recovers is un-flagged.
    """
    now_iso = now.isoformat()
    flags: list[tuple[str, str, float, int, str]] = []
    for feature, n, k in resolved_outcomes_by_structure_feature(store):
        hit_rate = k / n if n else 0.0
        if n >= MIN_SAMPLE and hit_rate < _NULL_P:
            flags.append((feature, "negative_edge", hit_rate, n, now_iso))
    replace_decay_flags(store, flags)
    logger.info("structures_decay_flagged", flagged=len(flags))
    return DecayReport(run_at=now_iso, flagged=[f[0] for f in flags])
