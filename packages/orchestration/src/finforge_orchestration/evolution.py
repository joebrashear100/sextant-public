"""The evolutionary layer — Phase 4: breed winners, retire losers.

Level-3 meta-learning tells the machine WHICH structures pay; evolution acts on it.
`evolve_population` reads the FDR-confirmed structures (ADR-0025) and breeds new
hypotheses in their *neighborhood* - single-axis mutations (toggle a gate, shift the
holding window) of a confirmed parent - so the search intensifies around what works
instead of only sampling the fixed seed space. Children carry `origin=mutation`, a
`parent_id`, and `generation+1`, so lineage is traceable.

Retirement is handled implicitly and correctly by the existing machinery: decayed
features get a low learned posterior, and `hypothesis_space.hypothesis_weight`
already samples toward high-posterior features, so losers are deprioritized without a
separate cull. Evolution's job is the other half: directed local search around
proven winners.

Deterministic (a fixed set of single-axis mutations per winner, no RNG) and
idempotent (children dedupe by structural id; re-running refreshes rather than
duplicates). Bred routes are those with a defined, gate-shaped mutation
neighborhood: ``catalyst_discovery`` and, since ADR-0034,
``options_positioning`` (a parallel reconstruct/mutate path with its own two
axes). ``mechanical_lab`` is NOT bred - a lab strategy's "structure" is its
external rule, not a set of gates, so mutating its gates is meaningless.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime

from finforge_core.enums import CatalystType, EdgeSource, HypothesisOrigin
from finforge_core.logging import get_logger
from finforge_core.models.hypothesis import Hypothesis
from finforge_store.db import EvidenceStore
from finforge_store.queries.hypotheses import all_hypotheses, confirmed_features
from finforge_store.writers.hypotheses import upsert_hypothesis
from pydantic import BaseModel, ConfigDict, Field

from finforge_orchestration.hypothesis_compiler import (
    HypothesisCompileError,
    compile_hypothesis,
)

logger = get_logger("orchestration.evolution")


@dataclass(frozen=True)
class _Gates:
    """A parent's mutable structural axes, so mutations are simple field swaps."""

    floor: bool
    insider: bool
    evidence: bool
    hold_min: int
    hold_max: int


@dataclass(frozen=True)
class _OptionsGates:
    """An options-positioning parent's mutable structural axes (ADR-0034)."""

    iv_rank: bool
    unusual_volume: bool
    hold_min: int
    hold_max: int


class EvolutionReport(BaseModel):
    """Result of one breeding pass."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_at: str
    parents: list[str] = Field(default_factory=list)
    children: list[str] = Field(default_factory=list)


def _reconstruct_parent(row: dict[str, object]) -> Hypothesis | None:
    """Rebuild a catalyst-gated :class:`Hypothesis` from a stored row, or None.

    Mechanical structures and rows whose features name no valid catalyst type are
    not bred (return None). ``min_adv_usd`` / hold window default (they are not
    persisted and do not affect which mutations are meaningful).
    """
    if str(row.get("route") or "") != "catalyst_discovery":
        return None
    try:
        features = list(json.loads(str(row["structure_features"])))
        edge = EdgeSource(str(row["edge_source"]))
    except (TypeError, KeyError, ValueError, json.JSONDecodeError):
        return None
    catalyst_types = tuple(
        ct
        for feature in features
        if isinstance(feature, str) and feature.startswith("catalyst:")
        for ct in [_safe_catalyst(feature.split(":", 1)[1])]
        if ct is not None
    )
    if not catalyst_types:
        return None
    try:
        return Hypothesis(
            name=str(row["name"]),
            thesis=str(row["thesis"]),
            edge_source=edge,
            catalyst_gated=True,
            catalyst_types=catalyst_types,
            require_structural_floor="floor_gated" in features,
            require_insider_cluster="insider_confirmed" in features,
            require_primary_evidence="evidence_gated" in features,
            generation=int(str(row.get("generation") or 0)),
        )
    except (ValueError, KeyError):
        return None


def _safe_catalyst(value: str) -> CatalystType | None:
    try:
        return CatalystType(value)
    except ValueError:
        return None


def _reconstruct_options_parent(row: dict[str, object]) -> Hypothesis | None:
    """Rebuild an options-positioning :class:`Hypothesis` from a stored row, or None.

    Parallel to :func:`_reconstruct_parent`: no catalyst types to parse (this
    route has none), just the two options-positioning gates read back off the
    persisted ``structure_features`` tags.
    """
    if str(row.get("route") or "") != "options_positioning":
        return None
    try:
        features = list(json.loads(str(row["structure_features"])))
        edge = EdgeSource(str(row["edge_source"]))
    except (TypeError, KeyError, ValueError, json.JSONDecodeError):
        return None
    try:
        return Hypothesis(
            name=str(row["name"]),
            thesis=str(row["thesis"]),
            edge_source=edge,
            catalyst_gated=False,
            require_iv_rank_extreme="iv_rank_gated" in features,
            require_unusual_options_volume="unusual_volume_gated" in features,
            generation=int(str(row.get("generation") or 0)),
        )
    except (ValueError, KeyError):
        return None


def _child(parent: Hypothesis, gates: _Gates, tag: str, *, parent_id: str) -> Hypothesis:
    """Build a mutated child of ``parent`` with the given gate configuration.

    ``parent_id`` is the parent's STORED hypothesis id (the persisted reference),
    not necessarily the reconstructed structural hash - so the lineage link points
    at the real row even if the two ever diverge.
    """
    return Hypothesis(
        name=f"{parent.name} [mut:{tag}]",
        thesis=f"Mutation ({tag}) of a confirmed structure: {parent.thesis}",
        edge_source=parent.edge_source,
        catalyst_gated=True,
        catalyst_types=parent.catalyst_types,
        min_adv_usd=parent.min_adv_usd,
        require_structural_floor=gates.floor,
        require_insider_cluster=gates.insider,
        require_primary_evidence=gates.evidence,
        hold_days_min=gates.hold_min,
        hold_days_max=gates.hold_max,
        origin=HypothesisOrigin.MUTATION,
        generation=parent.generation + 1,
        parent_id=parent_id,
    )


def _mutations(parent: Hypothesis, *, parent_id: str) -> list[Hypothesis]:
    """The single-axis neighbors of a confirmed parent (deterministic)."""
    base = _Gates(
        floor=parent.require_structural_floor,
        insider=parent.require_insider_cluster,
        evidence=parent.require_primary_evidence,
        hold_min=parent.hold_days_min,
        hold_max=parent.hold_days_max,
    )
    variants = {
        "floor": replace(base, floor=not base.floor),
        "insider": replace(base, insider=not base.insider),
        "evidence": replace(base, evidence=not base.evidence),
        "hold": replace(base, hold_max=90 if base.hold_max != 90 else 180),
    }
    children = [_child(parent, gates, tag, parent_id=parent_id) for tag, gates in variants.items()]
    # Drop any mutation that collapses back onto the parent structure.
    return [c for c in children if c.hypothesis_id != parent.hypothesis_id]


def _options_child(
    parent: Hypothesis, gates: _OptionsGates, tag: str, *, parent_id: str
) -> Hypothesis:
    """Build a mutated options-positioning child of ``parent`` (parallel to :func:`_child`)."""
    return Hypothesis(
        name=f"{parent.name} [mut:{tag}]",
        thesis=f"Mutation ({tag}) of a confirmed structure: {parent.thesis}",
        edge_source=parent.edge_source,
        catalyst_gated=False,
        min_adv_usd=parent.min_adv_usd,
        require_iv_rank_extreme=gates.iv_rank,
        require_unusual_options_volume=gates.unusual_volume,
        hold_days_min=gates.hold_min,
        hold_days_max=gates.hold_max,
        origin=HypothesisOrigin.MUTATION,
        generation=parent.generation + 1,
        parent_id=parent_id,
    )


def _options_mutations(parent: Hypothesis, *, parent_id: str) -> list[Hypothesis]:
    """The single-axis neighbors of a confirmed options-positioning parent."""
    base = _OptionsGates(
        iv_rank=parent.require_iv_rank_extreme,
        unusual_volume=parent.require_unusual_options_volume,
        hold_min=parent.hold_days_min,
        hold_max=parent.hold_days_max,
    )
    variants = {
        "iv_rank": replace(base, iv_rank=not base.iv_rank),
        "unusual_volume": replace(base, unusual_volume=not base.unusual_volume),
        "hold": replace(base, hold_max=90 if base.hold_max != 90 else 180),
    }
    children = [
        _options_child(parent, gates, tag, parent_id=parent_id) for tag, gates in variants.items()
    ]
    return [c for c in children if c.hypothesis_id != parent.hypothesis_id]


# Breedable routes, tried in order per row: the first reconstructor that
# recognizes the row's route wins. Adding a new breedable route means adding a
# (reconstruct, mutate) pair here, not touching the loop in evolve_population.
_BREEDERS: tuple[
    tuple[Callable[[dict[str, object]], Hypothesis | None], Callable[..., list[Hypothesis]]], ...
] = (
    (_reconstruct_parent, _mutations),
    (_reconstruct_options_parent, _options_mutations),
)


def evolve_population(store: EvidenceStore, *, now: datetime) -> EvolutionReport:
    """Breed single-axis mutations from FDR-confirmed structures. Idempotent.

    A hypothesis is a breeding parent when any of its structure features is
    confirmed. Each parent's mutation neighborhood is compiled and persisted
    (``origin=mutation``); children that fail to compile or that already exist as
    the same structure are simply refreshed/skipped. Retirement of losers is left
    to the sampler's edge-weighting (decayed features carry low posteriors).
    """
    now_iso = now.isoformat()
    confirmed = confirmed_features(store)
    if not confirmed:
        logger.info("evolution_no_confirmed_structures")
        return EvolutionReport(run_at=now_iso)

    parents: list[str] = []
    children: list[str] = []
    for row in all_hypotheses(store):
        # Breed only from BASE structures (seed/llm), never from mutations - so each
        # pass advances exactly one generation and stays idempotent instead of
        # exploding combinatorially as children that retain a confirmed feature
        # would otherwise become parents themselves next run.
        if str(row.get("origin") or "") == HypothesisOrigin.MUTATION.value:
            continue
        parent: Hypothesis | None = None
        mutate: Callable[..., list[Hypothesis]] | None = None
        for reconstruct, candidate_mutate in _BREEDERS:
            parent = reconstruct(row)
            if parent is not None:
                mutate = candidate_mutate
                break
        if parent is None or mutate is None:
            continue
        if not (set(parent.structure_features) & confirmed):
            continue  # only breed proven winners
        parent_id = str(row["hypothesis_id"])  # the persisted reference
        parents.append(parent_id)
        for child in mutate(parent, parent_id=parent_id):
            if _persist_child(store, child, now_iso=now_iso):
                children.append(child.hypothesis_id)

    logger.info("evolution_bred", parents=len(parents), children=len(children))
    return EvolutionReport(run_at=now_iso, parents=parents, children=sorted(set(children)))


def _persist_child(store: EvidenceStore, child: Hypothesis, *, now_iso: str) -> bool:
    """Compile and persist one child; return False if it cannot be compiled."""
    try:
        compiled = compile_hypothesis(child)
    except HypothesisCompileError:
        return False
    upsert_hypothesis(
        store,
        hypothesis_id=child.hypothesis_id,
        name=child.name,
        thesis=child.thesis,
        edge_source=child.edge_source.value,
        catalyst_gated=child.catalyst_gated,
        origin=child.origin.value,
        generation=child.generation,
        parent_id=child.parent_id,
        structure_features=child.structure_features,
        route=compiled.route,
        created_at=now_iso,
    )
    return True
