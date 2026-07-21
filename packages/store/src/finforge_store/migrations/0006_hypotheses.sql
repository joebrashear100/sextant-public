-- 0006 — Meta strategy generator: hypotheses + structure-level meta-learning.
--
-- Three additions that lift self-tuning from the catalyst-type level (0005) to
-- the strategy-STRUCTURE level:
--
--   1. `hypotheses` — the population the generator invents/mutates. Each row is a
--      structural spec (Level 1/2). `structure_features` is a JSON array of the
--      feature tags the meta-learner scores (`floor_gated`, `insider_confirmed`,
--      `edge:mispricing_connected`, `catalyst:merger_close`, ...).
--   2. `order_outcomes.hypothesis_id` — links a graded outcome back to the
--      hypothesis that produced it, so realized edge can be credited to every
--      structure feature that hypothesis carried. Nullable + backward compatible:
--      pre-existing outcomes simply carry no hypothesis and are ignored by the
--      structure learner.
--   3. `learned_structure_edge` — a RECOMPUTED CACHE (like `learned_priors`) of the
--      Bayesian-shrunk favorable rate PER structure feature, re-derived from
--      graded outcomes on every `finforge reconcile`. Its presence means the
--      feature cleared the min-sample gate; the generator reads it to bias which
--      structures it proposes next.

CREATE TABLE IF NOT EXISTS hypotheses (
    hypothesis_id       TEXT PRIMARY KEY,   -- sha256 of the structural fields (16 hex)
    name                TEXT NOT NULL,
    thesis              TEXT NOT NULL,
    edge_source         TEXT NOT NULL,
    catalyst_gated      INTEGER NOT NULL,   -- 0/1
    origin              TEXT NOT NULL,      -- seed | llm | mutation
    generation          INTEGER NOT NULL DEFAULT 0,
    parent_id           TEXT,               -- hypothesis_id this was mutated from
    structure_features  TEXT NOT NULL,      -- JSON array of feature tags
    route               TEXT,               -- catalyst_discovery | mechanical_lab (compiled)
    created_at          TEXT NOT NULL       -- ISO timestamp first persisted
);

CREATE INDEX IF NOT EXISTS idx_hypotheses_origin ON hypotheses(origin);

-- Link graded outcomes to the hypothesis that produced them (nullable).
ALTER TABLE order_outcomes ADD COLUMN hypothesis_id TEXT REFERENCES hypotheses(hypothesis_id);

CREATE INDEX IF NOT EXISTS idx_outcomes_hypothesis ON order_outcomes(hypothesis_id);

-- Recomputed cache: one row per structure feature that cleared the min-sample gate.
CREATE TABLE IF NOT EXISTS learned_structure_edge (
    feature       TEXT PRIMARY KEY,     -- e.g. 'floor_gated', 'edge:mispricing_connected'
    n_resolved    INTEGER NOT NULL,     -- favorable + unfavorable outcomes carrying this feature
    n_favorable   INTEGER NOT NULL,     -- k within n_resolved
    prior_mean    REAL NOT NULL,        -- shrink-toward anchor (neutral 0.5 for features)
    posterior_p   REAL NOT NULL,        -- (prior_mean*K + k) / (K + n): the learned edge
    updated_at    TEXT NOT NULL         -- ISO timestamp of the reconcile that recomputed this
);
