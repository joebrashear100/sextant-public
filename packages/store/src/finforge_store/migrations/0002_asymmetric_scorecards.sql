-- v2.0 Asymmetric Trade Scorecard runs (FF-0141).
-- Coexists with the legacy scorecard_runs/criterion_scores tables during the
-- migration; the live MVP graph now derives its decision from these.

CREATE TABLE IF NOT EXISTS asymmetric_scorecard_runs (
    run_id          TEXT PRIMARY KEY,
    ticker          TEXT NOT NULL,
    rubric_version  TEXT NOT NULL,
    total_points    INTEGER NOT NULL,
    deployable      INTEGER NOT NULL,
    deploy_band     TEXT NOT NULL,
    size_low_usd    INTEGER NOT NULL,
    size_high_usd   INTEGER NOT NULL,
    filters_passed  INTEGER NOT NULL,
    disqualified    INTEGER NOT NULL,
    summary         TEXT NOT NULL,
    run_at          TEXT NOT NULL,
    correlation_id  TEXT
);

CREATE INDEX IF NOT EXISTS idx_asym_runs_ticker ON asymmetric_scorecard_runs(ticker);

CREATE TABLE IF NOT EXISTS asymmetric_criterion_points (
    run_id        TEXT NOT NULL REFERENCES asymmetric_scorecard_runs(run_id),
    criterion_id  INTEGER NOT NULL,
    name          TEXT NOT NULL,
    earned        INTEGER NOT NULL,
    maximum       INTEGER NOT NULL,
    rationale     TEXT NOT NULL,
    PRIMARY KEY (run_id, criterion_id)
);

CREATE TABLE IF NOT EXISTS asymmetric_gates (
    run_id     TEXT NOT NULL REFERENCES asymmetric_scorecard_runs(run_id),
    kind       TEXT NOT NULL,          -- 'filter' | 'disqualifier'
    gate_id    INTEGER NOT NULL,
    name       TEXT NOT NULL,
    triggered  INTEGER NOT NULL,
    rationale  TEXT NOT NULL,
    PRIMARY KEY (run_id, kind, gate_id)
);
