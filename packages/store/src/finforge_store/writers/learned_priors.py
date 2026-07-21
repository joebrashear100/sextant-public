"""Writer for the self-tuned probability-prior cache (learned_priors).

Primitive args only (no orchestration/scorer imports) so the store stays
dependency-clean per import-linter. The Bayesian-shrinkage math that decides
what to write lives in ``finforge_orchestration.recalibration``.
"""

from __future__ import annotations

from finforge_store.db import EvidenceStore


def upsert_learned_prior(
    store: EvidenceStore,
    *,
    catalyst_type: str,
    n_resolved: int,
    n_favorable: int,
    prior_mean: float,
    posterior_p: float,
    updated_at: str,
) -> None:
    """Insert or replace one catalyst type's learned prior.

    Idempotent on ``catalyst_type``: the tuner recomputes every reconcile, so a
    re-run overwrites the row in place rather than accumulating duplicates.
    """
    with store.transaction() as conn:
        conn.execute(
            "INSERT INTO learned_priors "
            "(catalyst_type, n_resolved, n_favorable, prior_mean, posterior_p, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(catalyst_type) DO UPDATE SET "
            "n_resolved = excluded.n_resolved, "
            "n_favorable = excluded.n_favorable, "
            "prior_mean = excluded.prior_mean, "
            "posterior_p = excluded.posterior_p, "
            "updated_at = excluded.updated_at",
            (
                catalyst_type,
                n_resolved,
                n_favorable,
                prior_mean,
                posterior_p,
                updated_at,
            ),
        )
