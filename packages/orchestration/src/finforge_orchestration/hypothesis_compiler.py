"""The hypothesis compiler — Level 2's bridge from spec to executable strategy.

A :class:`Hypothesis` is a declarative structure; the loop that discovers, places
and grades trades needs a *normalized, validated, route-tagged* form. That is
:class:`CompiledStrategy`, and :func:`compile_hypothesis` is the one-way door:

- it **validates** the hypothesis is actually executable (a catalyst-gated
  strategy must name at least one catalyst type; the holding window must be
  well-ordered; the ADV floor must be sane), raising :class:`HypothesisCompileError`
  on anything the downstream engines could not run; and
- it **routes** each hypothesis to the execution surface that fits it:
  ``catalyst_discovery`` (the existing binary event-driven track — discovery_v2 +
  the judge + the scorecard grade) for catalyst-gated structures,
  ``mechanical_lab`` (the rule-based strategy lab) for mechanical ones, or
  ``options_positioning`` (ADR-0034 — informed options-flow signals gating an
  equity entry) for structures whose edge source is ``options_positioning``.

The compiled form carries the ``structure_features`` verbatim so that when the
resulting order is graded, the Level-3 meta-learner can credit the realized
outcome back to the structures that produced it. Compilation is pure and total
(no I/O), so it is trivially unit-testable and safe to call in a tight loop.
"""

from __future__ import annotations

from typing import Literal

from finforge_core.enums import CatalystType, EdgeSource
from finforge_core.models.hypothesis import Hypothesis
from pydantic import BaseModel, ConfigDict, Field

CompileRoute = Literal["catalyst_discovery", "mechanical_lab", "options_positioning"]


class HypothesisCompileError(ValueError):
    """The hypothesis cannot be turned into a runnable strategy (with the reason)."""


class CompiledStrategy(BaseModel):
    """A validated, route-tagged strategy the execution surfaces can consume."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    hypothesis_id: str
    route: CompileRoute
    catalyst_types: tuple[CatalystType, ...] = ()
    min_adv_usd: float = Field(ge=0.0)
    require_structural_floor: bool = False
    require_insider_cluster: bool = False
    require_primary_evidence: bool = False
    require_iv_rank_extreme: bool = False
    require_unusual_options_volume: bool = False
    hold_days_min: int = Field(ge=0)
    hold_days_max: int = Field(ge=1)
    structure_features: tuple[str, ...] = ()


def compile_hypothesis(hypothesis: Hypothesis) -> CompiledStrategy:
    """Validate and normalize ``hypothesis`` into a runnable :class:`CompiledStrategy`.

    Raises :class:`HypothesisCompileError` when the spec is internally inconsistent
    or names something the engines cannot run. Chooses the route from
    ``catalyst_gated``: gated structures flow through the binary discovery track,
    ungated structures through the mechanical lab.
    """
    if hypothesis.hold_days_max < hypothesis.hold_days_min:
        raise HypothesisCompileError(
            f"hold window inverted: max {hypothesis.hold_days_max} "
            f"< min {hypothesis.hold_days_min} ({hypothesis.name!r})"
        )
    if hypothesis.catalyst_gated and not hypothesis.catalyst_types:
        raise HypothesisCompileError(
            f"catalyst-gated hypothesis names no catalyst types ({hypothesis.name!r})"
        )
    if not hypothesis.catalyst_gated and hypothesis.catalyst_types:
        raise HypothesisCompileError(
            f"mechanical hypothesis must not name catalyst types ({hypothesis.name!r})"
        )
    if not hypothesis.catalyst_gated and hypothesis.require_structural_floor:
        # A structural floor is earned from a catalyst's deal/asset context; a
        # mechanical probe has no such anchor, so this gate could never fire.
        raise HypothesisCompileError(
            f"mechanical hypothesis cannot require a structural floor ({hypothesis.name!r})"
        )
    is_options_positioning = hypothesis.edge_source == EdgeSource.OPTIONS_POSITIONING
    if is_options_positioning and hypothesis.catalyst_gated:
        raise HypothesisCompileError(
            f"options-positioning edge source cannot be catalyst-gated ({hypothesis.name!r})"
        )
    if not is_options_positioning and (
        hypothesis.require_iv_rank_extreme or hypothesis.require_unusual_options_volume
    ):
        raise HypothesisCompileError(
            "an options-positioning gate requires edge_source=options_positioning "
            f"({hypothesis.name!r})"
        )

    route: CompileRoute
    if is_options_positioning:
        route = "options_positioning"
    elif hypothesis.catalyst_gated:
        route = "catalyst_discovery"
    else:
        route = "mechanical_lab"
    return CompiledStrategy(
        hypothesis_id=hypothesis.hypothesis_id,
        route=route,
        catalyst_types=hypothesis.catalyst_types,
        min_adv_usd=hypothesis.min_adv_usd,
        require_structural_floor=hypothesis.require_structural_floor,
        require_insider_cluster=hypothesis.require_insider_cluster,
        require_primary_evidence=hypothesis.require_primary_evidence,
        require_iv_rank_extreme=hypothesis.require_iv_rank_extreme,
        require_unusual_options_volume=hypothesis.require_unusual_options_volume,
        hold_days_min=hypothesis.hold_days_min,
        hold_days_max=hypothesis.hold_days_max,
        structure_features=hypothesis.structure_features,
    )
