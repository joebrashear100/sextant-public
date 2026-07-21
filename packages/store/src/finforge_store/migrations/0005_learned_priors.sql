-- 0005 — Self-tuned probability priors (the "instincts" half of the loop).
--
-- One row per catalyst type holding the Bayesian-shrunk win probability learned
-- from graded `order_outcomes`. This is a RECOMPUTED CACHE, not a ledger: every
-- `finforge reconcile` re-derives it from scratch (see
-- `finforge_orchestration.recalibration.recalibrate_priors`), so the grading
-- history in `order_outcomes` remains the single source of truth. A row exists
-- only once a catalyst type has cleared the minimum-sample gate (n >= 5); its
-- mere presence means the learned prior is trustworthy enough to use as the
-- scorecard's BASE probability, ahead of the static literature CSVs.

CREATE TABLE IF NOT EXISTS learned_priors (
    catalyst_type TEXT PRIMARY KEY,
    n_resolved    INTEGER NOT NULL,   -- favorable + unfavorable (excludes inconclusive/pending)
    n_favorable   INTEGER NOT NULL,   -- k: the favorable count within n_resolved
    prior_mean    REAL NOT NULL,      -- the shrink-toward anchor used for this type
    posterior_p   REAL NOT NULL,      -- (prior_mean*K + k) / (K + n): the published learned prior
    updated_at    TEXT NOT NULL       -- ISO timestamp of the reconcile that recomputed this row
);
