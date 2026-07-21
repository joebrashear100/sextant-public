-- 0004 — Forward outcome grading (FF-0072 groundwork).
--
-- Links each PLACED order to the prediction it was placed on, then grades it
-- as fills / exits / catalyst resolutions arrive (via `finforge reconcile`).
-- The prediction half is denormalized ON PURPOSE: the loop re-scores every
-- cycle, so grading must join against what the card said AT TRADE TIME, not
-- what it says now. That immutability is what keeps the Brier score honest.

CREATE TABLE IF NOT EXISTS order_outcomes (
    order_id               TEXT PRIMARY KEY REFERENCES orders(order_id),
    ticker                 TEXT NOT NULL,
    -- prediction (captured at trade time; previously discarded) --------------
    asym_run_id            TEXT REFERENCES asymmetric_scorecard_runs(run_id),
    predicted_p            REAL,
    upside_to_target_pct   REAL,
    downside_to_floor_pct  REAL,
    predicted_ev_pct       REAL,      -- p*up - (1-p)*down, at trade time
    total_points           INTEGER,
    -- catalyst identity (for resolution timing) ------------------------------
    catalyst_type          TEXT,
    catalyst_expected_date TEXT,      -- ISO date
    -- realized (filled by reconciliation) ------------------------------------
    fill_price             TEXT,      -- Decimal-as-text, matches trades/lots
    fill_qty               TEXT,
    filled_at              TEXT,
    exit_price             TEXT,
    exit_qty               TEXT,
    exit_at                TEXT,
    realized_pnl_usd       TEXT,
    realized_pnl_pct       REAL,
    -- grading -----------------------------------------------------------------
    catalyst_resolution    TEXT NOT NULL DEFAULT 'pending'
        CHECK (catalyst_resolution IN ('favorable', 'unfavorable', 'inconclusive', 'pending')),
    outcome_status         TEXT NOT NULL DEFAULT 'awaiting_fill'
        CHECK (outcome_status IN ('awaiting_fill', 'open', 'closed', 'void')),
    last_reconciled_at     TEXT,
    correlation_id         TEXT
);

CREATE INDEX IF NOT EXISTS idx_outcomes_status ON order_outcomes(outcome_status);
CREATE INDEX IF NOT EXISTS idx_outcomes_ticker ON order_outcomes(ticker);

-- Snapshot of the 10 criterion points AT TRADE TIME so per-criterion hit-rate
-- is computable even if the same run_id were ever re-scored later. Mirrors
-- asymmetric_criterion_points minus the free-text rationale.
CREATE TABLE IF NOT EXISTS order_criterion_scores (
    order_id     TEXT NOT NULL REFERENCES order_outcomes(order_id),
    criterion_id INTEGER NOT NULL,
    name         TEXT NOT NULL,
    earned       INTEGER NOT NULL,
    maximum      INTEGER NOT NULL,
    PRIMARY KEY (order_id, criterion_id)
);

CREATE VIEW IF NOT EXISTS v_closed_outcomes AS
SELECT *
FROM order_outcomes
WHERE outcome_status = 'closed';

CREATE VIEW IF NOT EXISTS v_criterion_hits AS
SELECT c.criterion_id,
       c.name,
       c.earned,
       c.maximum,
       o.order_id,
       o.catalyst_resolution,
       o.realized_pnl_pct,
       o.predicted_p
FROM order_criterion_scores AS c
JOIN order_outcomes AS o ON o.order_id = c.order_id
WHERE o.outcome_status = 'closed';
