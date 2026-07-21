"""Read helpers for the self-tuned prior cache and its grading inputs.

Plain rows / primitives, no model imports — the store stays dependency-clean.
The grouping in :func:`resolved_outcomes_by_catalyst_type` is the raw material
the Bayesian tuner shrinks; :func:`learned_prior_for` is the hot-path read that
feeds scoring.
"""

from __future__ import annotations

from typing import Any

from finforge_store.db import EvidenceStore

# A catalyst outcome is "resolved" (usable evidence) only when it graded either
# way; inconclusive/pending resolutions carry no signal about the base rate.
_RESOLVED = ("favorable", "unfavorable")


def resolved_outcomes_by_catalyst_type(store: EvidenceStore) -> list[tuple[str, int, int]]:
    """Per catalyst type: ``(catalyst_type, n_resolved, n_favorable)``.

    Aggregates graded ``order_outcomes`` — counting resolved outcomes and, of
    those, the favorable ones. Rows with a NULL ``catalyst_type`` (e.g. a
    catalyst-less order) are excluded, since they can't key a learned prior.
    """
    cur = store.conn.execute(
        "SELECT catalyst_type, "
        "       COUNT(*) AS n_resolved, "
        "       SUM(CASE WHEN catalyst_resolution = 'favorable' THEN 1 ELSE 0 END) AS n_favorable "
        "FROM order_outcomes "
        "WHERE catalyst_type IS NOT NULL "
        "  AND catalyst_resolution IN (?, ?) "
        "GROUP BY catalyst_type "
        "ORDER BY catalyst_type",
        _RESOLVED,
    )
    return [(str(r["catalyst_type"]), int(r["n_resolved"]), int(r["n_favorable"])) for r in cur]


def learned_prior_for(store: EvidenceStore, catalyst_type: str) -> float | None:
    """The learned posterior probability for ``catalyst_type``, or None if unlearned.

    A row exists only once the type cleared the min-sample gate, so a hit is
    already trustworthy — the caller need not re-check ``n``.
    """
    cur = store.conn.execute(
        "SELECT posterior_p FROM learned_priors WHERE catalyst_type = ?",
        (catalyst_type,),
    )
    row = cur.fetchone()
    return float(row["posterior_p"]) if row is not None else None


def all_learned_priors(store: EvidenceStore) -> list[dict[str, Any]]:
    """Every learned-prior row, for the operator-facing view (best-learned first)."""
    cur = store.conn.execute(
        "SELECT catalyst_type, n_resolved, n_favorable, prior_mean, posterior_p, updated_at "
        "FROM learned_priors ORDER BY catalyst_type"
    )
    return [dict(r) for r in cur.fetchall()]
