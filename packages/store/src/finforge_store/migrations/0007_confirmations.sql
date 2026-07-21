-- 0007 — Scientific immune system: multiple-testing confirmation + regime + decay.
--
-- The structure meta-learner (0006) publishes a Bayesian-shrunk edge per feature,
-- but a *learned posterior is not a verified edge*: scan many structures for years
-- and some clear the gate by luck. These tables add the discipline that makes
-- "verified" trustworthy:
--
--   1. `structure_confirmations` — one row per feature that was TESTED for a real
--      edge. `is_confirmed` is set only when the feature's favorable rate beats the
--      p=0.5 null AND survives a Benjamini-Hochberg false-discovery-rate correction
--      across all features tested this pass (`n_tested`). A recomputed cache, like
--      `learned_structure_edge`.
--   2. `order_outcomes.regime_label` — the market regime (risk_on/neutral/risk_off)
--      captured AT PLACEMENT, so edge can later be read conditioned on regime and
--      regime-shift decay detected. Nullable + backward compatible.
--   3. `structure_decay_flags` — features whose evidence says they do NOT pay (a
--      retirement queue the generator reads to stop proposing losers). Recomputed.

CREATE TABLE IF NOT EXISTS structure_confirmations (
    feature        TEXT PRIMARY KEY,   -- e.g. 'floor_gated', 'strategy:rsi2_meanrev'
    n_resolved     INTEGER NOT NULL,
    n_favorable    INTEGER NOT NULL,
    p_value        REAL NOT NULL,       -- one-sided binomial vs p0=0.5 (no-edge null)
    is_confirmed   INTEGER NOT NULL,    -- 0/1: survived BH-FDR AND positive direction
    corrected_alpha REAL NOT NULL,      -- the BH threshold this feature was judged at
    n_tested       INTEGER NOT NULL,    -- how many features were tested this pass (m)
    confirmed_at   TEXT NOT NULL
);

ALTER TABLE order_outcomes ADD COLUMN regime_label TEXT;

CREATE TABLE IF NOT EXISTS structure_decay_flags (
    feature      TEXT PRIMARY KEY,
    reason       TEXT NOT NULL,         -- e.g. 'negative_edge'
    hit_rate     REAL NOT NULL,
    n_resolved   INTEGER NOT NULL,
    flagged_at   TEXT NOT NULL
);
