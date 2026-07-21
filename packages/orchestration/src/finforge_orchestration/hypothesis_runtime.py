"""Load the active compiled hypothesis population for the autonomous loop.

Phase 1 closes the meta loop: the generator persists structures (`hypotheses`
table), and the autotrade cycle attributes each placed catalyst trade to the most
specific structure it instantiates. This module is the bridge - it reads the
persisted, catalyst-routed population and reconstructs the placement-relevant
:class:`CompiledStrategy` for each.

Reconstruction is from the stored ``structure_features`` (not a re-run of the
compiler on a full :class:`Hypothesis`), because that is exactly the information
placement needs: the catalyst types in scope (``catalyst:<type>`` tags) and the
structural gates (``floor_gated`` / ``insider_confirmed`` / ``evidence_gated``).
``min_adv_usd`` and the holding window are not used at placement (they belong to
sizing/exit and the mechanical lab), so they are filled with harmless defaults and
never drive a decision here.
"""

from __future__ import annotations

import json

from finforge_core.enums import CatalystType
from finforge_core.logging import get_logger
from finforge_store.db import EvidenceStore
from finforge_store.queries.hypotheses import all_hypotheses

from finforge_orchestration.hypothesis_compiler import CompiledStrategy

logger = get_logger("orchestration.hypothesis_runtime")

_CATALYST_ROUTE = "catalyst_discovery"
_OPTIONS_POSITIONING_ROUTE = "options_positioning"
# Placement-irrelevant placeholders (see module docstring): sizing uses the
# scorer's fixed caps and exits are catalyst-date driven, so these never bind.
_PLACEHOLDER_MIN_ADV_USD = 5_000_000.0
_PLACEHOLDER_HOLD_MIN = 1
_PLACEHOLDER_HOLD_MAX = 180


def _compiled_from_row(row: dict[str, object]) -> CompiledStrategy | None:
    """Reconstruct a placement :class:`CompiledStrategy` from a stored hypothesis row.

    Returns None for non-catalyst structures or rows whose features name no valid
    catalyst type (nothing to place), so the caller can filter with truthiness.
    """
    if str(row.get("route") or "") != _CATALYST_ROUTE:
        return None
    try:
        features = tuple(json.loads(str(row["structure_features"])))
    except (TypeError, KeyError, json.JSONDecodeError):
        return None

    catalyst_types: list[CatalystType] = []
    for feature in features:
        if isinstance(feature, str) and feature.startswith("catalyst:"):
            try:
                catalyst_types.append(CatalystType(feature.split(":", 1)[1]))
            except ValueError:
                continue  # unknown catalyst tag; skip it
    if not catalyst_types:
        return None

    return CompiledStrategy(
        hypothesis_id=str(row["hypothesis_id"]),
        route=_CATALYST_ROUTE,
        catalyst_types=tuple(catalyst_types),
        min_adv_usd=_PLACEHOLDER_MIN_ADV_USD,
        require_structural_floor="floor_gated" in features,
        require_insider_cluster="insider_confirmed" in features,
        require_primary_evidence="evidence_gated" in features,
        hold_days_min=_PLACEHOLDER_HOLD_MIN,
        hold_days_max=_PLACEHOLDER_HOLD_MAX,
        structure_features=features,
    )


def active_catalyst_hypotheses(store: EvidenceStore) -> list[CompiledStrategy]:
    """Every persisted catalyst-routed structure, as a placement-ready CompiledStrategy.

    The list the autotrade cycle attributes placements against. Empty when nothing
    has been generated yet, in which case placement runs unattributed (backward
    compatible with the pre-meta loop).
    """
    compiled = [c for row in all_hypotheses(store) if (c := _compiled_from_row(row)) is not None]
    logger.info("active_hypotheses_loaded", count=len(compiled))
    return compiled


def _compiled_options_positioning_from_row(row: dict[str, object]) -> CompiledStrategy | None:
    """Reconstruct a placement :class:`CompiledStrategy` for an options-positioning row.

    Mirrors :func:`_compiled_from_row` for the ADR-0034 route: no catalyst types to
    parse (this route has none), just the two options-positioning gates read back
    off the persisted ``structure_features`` tags.
    """
    if str(row.get("route") or "") != _OPTIONS_POSITIONING_ROUTE:
        return None
    try:
        features = tuple(json.loads(str(row["structure_features"])))
    except (TypeError, KeyError, json.JSONDecodeError):
        return None
    return CompiledStrategy(
        hypothesis_id=str(row["hypothesis_id"]),
        route=_OPTIONS_POSITIONING_ROUTE,
        min_adv_usd=_PLACEHOLDER_MIN_ADV_USD,
        require_iv_rank_extreme="iv_rank_gated" in features,
        require_unusual_options_volume="unusual_volume_gated" in features,
        hold_days_min=_PLACEHOLDER_HOLD_MIN,
        hold_days_max=_PLACEHOLDER_HOLD_MAX,
        structure_features=features,
    )


def active_options_positioning_hypotheses(store: EvidenceStore) -> list[CompiledStrategy]:
    """Every persisted options-positioning-routed structure, placement-ready.

    Parallel to :func:`active_catalyst_hypotheses` for the ADR-0034 route. Empty
    until ``finforge hypothesize`` (or the evolutionary breeder) has produced at
    least one options-positioning structure, in which case the cycle is a no-op.
    """
    compiled = [
        c
        for row in all_hypotheses(store)
        if (c := _compiled_options_positioning_from_row(row)) is not None
    ]
    logger.info("active_options_positioning_hypotheses_loaded", count=len(compiled))
    return compiled
