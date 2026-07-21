-- Initial schema for finforge evidence store.
-- Migration 0001. Idempotent (uses IF NOT EXISTS).

CREATE TABLE IF NOT EXISTS facts (
    fact_id TEXT PRIMARY KEY,                  -- = content_hash
    kind TEXT NOT NULL,                        -- enum FactKind
    ticker TEXT NOT NULL,
    source TEXT NOT NULL,
    fetched_at TEXT NOT NULL,                  -- ISO-8601 UTC
    observed_at TEXT NOT NULL,
    payload_version INTEGER NOT NULL DEFAULT 1,
    payload_json TEXT NOT NULL,                -- full Pydantic model_dump(mode=json)
    correlation_id TEXT
);

CREATE INDEX IF NOT EXISTS idx_facts_ticker ON facts(ticker);
CREATE INDEX IF NOT EXISTS idx_facts_kind_ticker ON facts(kind, ticker);
CREATE INDEX IF NOT EXISTS idx_facts_observed_at ON facts(observed_at);

CREATE TABLE IF NOT EXISTS cross_checks (
    cross_check_id TEXT PRIMARY KEY,
    primary_fact_id TEXT NOT NULL REFERENCES facts(fact_id),
    secondary_fact_id TEXT NOT NULL REFERENCES facts(fact_id),
    metric_name TEXT NOT NULL,
    primary_value TEXT NOT NULL,
    secondary_value TEXT NOT NULL,
    delta_pct REAL NOT NULL,
    agrees INTEGER NOT NULL,                   -- 0 / 1
    threshold_pct REAL NOT NULL,
    checked_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_cross_checks_primary ON cross_checks(primary_fact_id);
CREATE INDEX IF NOT EXISTS idx_cross_checks_secondary ON cross_checks(secondary_fact_id);

CREATE TABLE IF NOT EXISTS scorecard_runs (
    scorecard_run_id TEXT PRIMARY KEY,
    ticker TEXT NOT NULL,
    run_at TEXT NOT NULL,
    aggregate_score REAL NOT NULL,
    aggregate_method TEXT NOT NULL,
    correlation_id TEXT
);

CREATE INDEX IF NOT EXISTS idx_scorecard_runs_ticker ON scorecard_runs(ticker);

CREATE TABLE IF NOT EXISTS criterion_scores (
    scorecard_run_id TEXT NOT NULL REFERENCES scorecard_runs(scorecard_run_id),
    criterion_id INTEGER NOT NULL,
    criterion_name TEXT NOT NULL,
    score REAL NOT NULL,
    confidence REAL NOT NULL,
    rubric_version TEXT NOT NULL,
    rationale TEXT NOT NULL,
    PRIMARY KEY (scorecard_run_id, criterion_id)
);

CREATE TABLE IF NOT EXISTS criterion_evidence (
    scorecard_run_id TEXT NOT NULL,
    criterion_id INTEGER NOT NULL,
    fact_id TEXT NOT NULL REFERENCES facts(fact_id),
    PRIMARY KEY (scorecard_run_id, criterion_id, fact_id),
    FOREIGN KEY (scorecard_run_id, criterion_id)
        REFERENCES criterion_scores(scorecard_run_id, criterion_id)
);

CREATE TABLE IF NOT EXISTS rule_checks (
    rule_check_id TEXT PRIMARY KEY,
    rule_id TEXT NOT NULL,
    rule_name TEXT NOT NULL,
    severity TEXT NOT NULL,
    passed INTEGER NOT NULL,
    rationale TEXT NOT NULL,
    overridden INTEGER NOT NULL DEFAULT 0,
    override_id TEXT,
    checked_at TEXT NOT NULL,
    correlation_id TEXT
);

CREATE TABLE IF NOT EXISTS recommendations (
    recommendation_id TEXT PRIMARY KEY,
    ticker TEXT NOT NULL,
    decision TEXT NOT NULL,
    target_size_pct REAL,
    rationale TEXT NOT NULL,
    scorecard_run_id TEXT NOT NULL REFERENCES scorecard_runs(scorecard_run_id),
    debate_id TEXT,
    invalidation TEXT,
    catalyst_link TEXT,
    confidence REAL NOT NULL,
    expires_at TEXT,
    cost_usd TEXT,
    issued_at TEXT NOT NULL,
    correlation_id TEXT,
    schema_version INTEGER NOT NULL DEFAULT 1
);

CREATE INDEX IF NOT EXISTS idx_recommendations_ticker ON recommendations(ticker);
CREATE INDEX IF NOT EXISTS idx_recommendations_issued_at ON recommendations(issued_at);

CREATE TABLE IF NOT EXISTS recommendation_rule_checks (
    recommendation_id TEXT NOT NULL REFERENCES recommendations(recommendation_id),
    rule_check_id TEXT NOT NULL REFERENCES rule_checks(rule_check_id),
    PRIMARY KEY (recommendation_id, rule_check_id)
);

CREATE TABLE IF NOT EXISTS agent_runs (
    agent_run_id TEXT PRIMARY KEY,
    agent_name TEXT NOT NULL,
    ticker TEXT,
    output_json TEXT NOT NULL,
    prompt_version TEXT,
    model_name TEXT,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd TEXT,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    correlation_id TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_agent_runs_ticker ON agent_runs(ticker);
CREATE INDEX IF NOT EXISTS idx_agent_runs_correlation ON agent_runs(correlation_id);

CREATE TABLE IF NOT EXISTS agent_run_evidence (
    agent_run_id TEXT NOT NULL REFERENCES agent_runs(agent_run_id),
    fact_id TEXT NOT NULL REFERENCES facts(fact_id),
    PRIMARY KEY (agent_run_id, fact_id)
);

CREATE TABLE IF NOT EXISTS positions_snapshots (
    snapshot_id TEXT PRIMARY KEY,
    snapshot_at TEXT NOT NULL,
    ticker TEXT NOT NULL,
    payload_json TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_positions_snapshots_ticker ON positions_snapshots(ticker);

CREATE TABLE IF NOT EXISTS trades (
    trade_id TEXT PRIMARY KEY,
    ticker TEXT NOT NULL,
    side TEXT NOT NULL,
    shares TEXT NOT NULL,
    price TEXT NOT NULL,
    executed_at TEXT NOT NULL,
    account_id TEXT NOT NULL,
    thesis TEXT,
    invalidation TEXT,
    catalyst_link TEXT,
    notes TEXT
);

CREATE INDEX IF NOT EXISTS idx_trades_ticker ON trades(ticker);
CREATE INDEX IF NOT EXISTS idx_trades_executed_at ON trades(executed_at);

CREATE TABLE IF NOT EXISTS lots (
    lot_id TEXT PRIMARY KEY,
    ticker TEXT NOT NULL,
    acquired_at TEXT NOT NULL,
    shares TEXT NOT NULL,
    cost_basis_per_share TEXT NOT NULL,
    account_id TEXT NOT NULL,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS overrides (
    override_id TEXT PRIMARY KEY,
    rule_id TEXT NOT NULL,
    action_id TEXT,
    user_id TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    rationale TEXT NOT NULL,
    audit_hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS debates (
    debate_id TEXT PRIMARY KEY,
    ticker TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    rounds_json TEXT NOT NULL,
    correlation_id TEXT
);

CREATE TABLE IF NOT EXISTS alerts (
    alert_id TEXT PRIMARY KEY,
    severity TEXT NOT NULL,
    ticker TEXT,
    title TEXT NOT NULL,
    body TEXT,
    correlation_id TEXT,
    delivered_at TEXT,
    delivery_channel TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_alerts_severity ON alerts(severity);
CREATE INDEX IF NOT EXISTS idx_alerts_created_at ON alerts(created_at);

CREATE TABLE IF NOT EXISTS api_usage (
    usage_id INTEGER PRIMARY KEY AUTOINCREMENT,
    provider TEXT NOT NULL,
    endpoint TEXT NOT NULL,
    model TEXT,
    input_tokens INTEGER,
    output_tokens INTEGER,
    cost_usd TEXT,
    correlation_id TEXT,
    called_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_api_usage_called_at ON api_usage(called_at);
CREATE INDEX IF NOT EXISTS idx_api_usage_provider ON api_usage(provider);
