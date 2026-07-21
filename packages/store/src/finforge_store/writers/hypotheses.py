"""Writers for the hypothesis population and the structure-edge cache.

Primitive args only (no core/orchestration/agent imports) so the store stays
dependency-clean per import-linter; ``json`` is stdlib. The Bayesian math that
decides what structure-edge to write lives in
``finforge_orchestration.recalibration``; here we only persist rows.
"""

from __future__ import annotations

import json
from collections.abc import Sequence

from finforge_store.db import EvidenceStore


def upsert_hypothesis(
    store: EvidenceStore,
    *,
    hypothesis_id: str,
    name: str,
    thesis: str,
    edge_source: str,
    catalyst_gated: bool,
    origin: str,
    generation: int,
    parent_id: str | None,
    structure_features: Sequence[str],
    route: str | None,
    created_at: str,
) -> None:
    """Insert a hypothesis, or refresh its mutable fields if the structure recurs.

    Idempotent on ``hypothesis_id`` (the structural hash): a rediscovered
    structure updates its descriptive/provenance fields in place rather than
    duplicating, so the population never fragments. ``structure_features`` is
    stored as a JSON array so the meta-learner can expand it per feature.
    """
    with store.transaction() as conn:
        conn.execute(
            "INSERT INTO hypotheses "
            "(hypothesis_id, name, thesis, edge_source, catalyst_gated, origin, "
            " generation, parent_id, structure_features, route, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(hypothesis_id) DO UPDATE SET "
            "name = excluded.name, thesis = excluded.thesis, "
            "edge_source = excluded.edge_source, catalyst_gated = excluded.catalyst_gated, "
            "origin = excluded.origin, generation = excluded.generation, "
            "parent_id = excluded.parent_id, structure_features = excluded.structure_features, "
            "route = excluded.route",
            (
                hypothesis_id,
                name,
                thesis,
                edge_source,
                int(catalyst_gated),
                origin,
                generation,
                parent_id,
                json.dumps(list(structure_features)),
                route,
                created_at,
            ),
        )


def set_outcome_hypothesis(store: EvidenceStore, *, order_id: str, hypothesis_id: str) -> None:
    """Tag an existing ``order_outcomes`` row with the hypothesis that produced it.

    This is the link the structure meta-learner joins on: without it a graded
    outcome credits no feature. Called when a trade is placed from a compiled
    hypothesis; a no-op if the order has no outcome row yet.
    """
    with store.transaction() as conn:
        conn.execute(
            "UPDATE order_outcomes SET hypothesis_id = ? WHERE order_id = ?",
            (hypothesis_id, order_id),
        )


def replace_structure_confirmations(
    store: EvidenceStore, rows: list[tuple[str, int, int, float, bool, float, int, str]]
) -> None:
    """Replace the whole structure-confirmation cache with this pass's rows.

    Recompute-and-replace (not per-feature upsert) so a feature no longer tested
    leaves no stale confirmation behind. Each row is
    ``(feature, n_resolved, n_favorable, p_value, is_confirmed, corrected_alpha,
    n_tested, confirmed_at)``.
    """
    with store.transaction() as conn:
        conn.execute("DELETE FROM structure_confirmations")
        conn.executemany(
            "INSERT INTO structure_confirmations "
            "(feature, n_resolved, n_favorable, p_value, is_confirmed, corrected_alpha, "
            " n_tested, confirmed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [(f, n, k, p, int(c), a, m, at) for (f, n, k, p, c, a, m, at) in rows],
        )


def replace_decay_flags(store: EvidenceStore, rows: list[tuple[str, str, float, int, str]]) -> None:
    """Replace the whole decay-flag (retirement) cache with this pass's rows.

    Each row is ``(feature, reason, hit_rate, n_resolved, flagged_at)``. Replace
    semantics so a feature that recovers is un-flagged automatically.
    """
    with store.transaction() as conn:
        conn.execute("DELETE FROM structure_decay_flags")
        conn.executemany(
            "INSERT INTO structure_decay_flags "
            "(feature, reason, hit_rate, n_resolved, flagged_at) VALUES (?, ?, ?, ?, ?)",
            rows,
        )


def upsert_structure_edge(
    store: EvidenceStore,
    *,
    feature: str,
    n_resolved: int,
    n_favorable: int,
    prior_mean: float,
    posterior_p: float,
    updated_at: str,
) -> None:
    """Insert or replace one structure feature's learned edge (idempotent on feature)."""
    with store.transaction() as conn:
        conn.execute(
            "INSERT INTO learned_structure_edge "
            "(feature, n_resolved, n_favorable, prior_mean, posterior_p, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(feature) DO UPDATE SET "
            "n_resolved = excluded.n_resolved, n_favorable = excluded.n_favorable, "
            "prior_mean = excluded.prior_mean, posterior_p = excluded.posterior_p, "
            "updated_at = excluded.updated_at",
            (feature, n_resolved, n_favorable, prior_mean, posterior_p, updated_at),
        )
