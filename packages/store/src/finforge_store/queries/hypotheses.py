"""Read helpers for the hypothesis population and structure-edge meta-learning.

Plain rows / primitives, no model imports. :func:`resolved_outcomes_by_structure_feature`
is the raw material the structure meta-learner shrinks — it expands each graded
outcome's hypothesis into its feature tags and tallies favorable/resolved per
feature. :func:`feature_edge_weights` is the hot-path read that steers generation.
"""

from __future__ import annotations

import json
from typing import Any

from finforge_store.db import EvidenceStore

# Only two-sided resolutions carry base-rate signal (mirrors learned_priors).
_RESOLVED = ("favorable", "unfavorable")


def resolved_outcomes_by_structure_feature(store: EvidenceStore) -> list[tuple[str, int, int]]:
    """Per structure feature: ``(feature, n_resolved, n_favorable)``.

    Joins graded ``order_outcomes`` to the ``hypotheses`` that produced them,
    expands each hypothesis's JSON ``structure_features`` array, and credits the
    outcome to every feature it carried. Feature expansion is done in Python (not
    ``json_each``) so the query runs on any SQLite build. Results are sorted by
    feature for stable downstream ordering.
    """
    cur = store.conn.execute(
        "SELECT h.structure_features AS features, o.catalyst_resolution AS resolution "
        "FROM order_outcomes AS o "
        "JOIN hypotheses AS h ON h.hypothesis_id = o.hypothesis_id "
        "WHERE o.hypothesis_id IS NOT NULL "
        "  AND o.catalyst_resolution IN (?, ?)",
        _RESOLVED,
    )
    tally: dict[str, list[int]] = {}  # feature -> [n_resolved, n_favorable]
    for row in cur:
        try:
            features = json.loads(row["features"])
        except (TypeError, json.JSONDecodeError):
            continue
        favorable = 1 if row["resolution"] == "favorable" else 0
        for feature in features:
            slot = tally.setdefault(str(feature), [0, 0])
            slot[0] += 1
            slot[1] += favorable
    return [(feature, counts[0], counts[1]) for feature, counts in sorted(tally.items())]


def all_structure_edges(store: EvidenceStore) -> list[dict[str, Any]]:
    """Every learned structure-edge row, best learned edge first (for the view)."""
    cur = store.conn.execute(
        "SELECT feature, n_resolved, n_favorable, prior_mean, posterior_p, updated_at "
        "FROM learned_structure_edge ORDER BY posterior_p DESC, feature"
    )
    return [dict(r) for r in cur.fetchall()]


def feature_edge_weights(store: EvidenceStore) -> dict[str, float]:
    """Map ``feature -> posterior_p`` for every learned structure feature.

    The generator (Level 1 sampling + Level 2 proposer) consumes this to bias
    toward structures that have paid. Empty until features clear the min-sample
    gate, in which case sampling falls back to neutral.
    """
    cur = store.conn.execute("SELECT feature, posterior_p FROM learned_structure_edge")
    return {str(r["feature"]): float(r["posterior_p"]) for r in cur.fetchall()}


def confirmed_features(store: EvidenceStore) -> set[str]:
    """The set of structure features whose edge is FDR-confirmed (verified).

    The generator/shelf reads this to distinguish a merely-learned posterior from
    a structure whose edge survived multiple-testing correction.
    """
    cur = store.conn.execute("SELECT feature FROM structure_confirmations WHERE is_confirmed = 1")
    return {str(r["feature"]) for r in cur.fetchall()}


def all_confirmations(store: EvidenceStore) -> list[dict[str, Any]]:
    """Every tested structure feature with its confirmation verdict (for the view)."""
    cur = store.conn.execute(
        "SELECT feature, n_resolved, n_favorable, p_value, is_confirmed, corrected_alpha, "
        "       n_tested, confirmed_at "
        "FROM structure_confirmations ORDER BY is_confirmed DESC, p_value"
    )
    return [dict(r) for r in cur.fetchall()]


def all_decay_flags(store: EvidenceStore) -> list[dict[str, Any]]:
    """Every flagged (retirement-candidate) structure feature (for the view)."""
    cur = store.conn.execute(
        "SELECT feature, reason, hit_rate, n_resolved, flagged_at "
        "FROM structure_decay_flags ORDER BY hit_rate, feature"
    )
    return [dict(r) for r in cur.fetchall()]


def decayed_features(store: EvidenceStore) -> set[str]:
    """The set of structure features flagged for retirement (generator deprioritizes)."""
    cur = store.conn.execute("SELECT feature FROM structure_decay_flags")
    return {str(r["feature"]) for r in cur.fetchall()}


def all_hypotheses(store: EvidenceStore) -> list[dict[str, Any]]:
    """Every persisted hypothesis, newest generation first (for the view)."""
    cur = store.conn.execute(
        "SELECT hypothesis_id, name, thesis, edge_source, catalyst_gated, origin, "
        "       generation, parent_id, structure_features, route, created_at "
        "FROM hypotheses ORDER BY generation DESC, created_at DESC, name"
    )
    return [dict(r) for r in cur.fetchall()]
