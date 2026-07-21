-- Automatic paper-trading loop: orders, per-cycle audit, and the kill-switch /
-- Monte-Carlo-gate state (FF-0148).

CREATE TABLE IF NOT EXISTS orders (
    order_id         TEXT PRIMARY KEY,
    client_order_id  TEXT,
    broker_order_id  TEXT,
    ticker           TEXT NOT NULL,
    side             TEXT NOT NULL,
    notional_usd     INTEGER NOT NULL,
    status           TEXT NOT NULL,
    scorecard_run_id TEXT,
    dry_run          INTEGER NOT NULL DEFAULT 0,
    resolved         INTEGER NOT NULL DEFAULT 0,
    submitted_at     TEXT NOT NULL,
    correlation_id   TEXT
);

CREATE INDEX IF NOT EXISTS idx_orders_ticker ON orders(ticker);

CREATE TABLE IF NOT EXISTS autotrade_runs (
    run_id          TEXT PRIMARY KEY,
    started_at      TEXT NOT NULL,
    finished_at     TEXT,
    candidates_seen INTEGER NOT NULL DEFAULT 0,
    placed          INTEGER NOT NULL DEFAULT 0,
    skipped_json    TEXT,
    reason          TEXT,
    correlation_id  TEXT
);

-- Single-row control table. enabled = the kill switch; mc_gate_passed = the
-- Monte Carlo go-live gate. Both default OFF so the loop is dormant until a
-- human explicitly arms it and the simulator has cleared.
CREATE TABLE IF NOT EXISTS autotrade_state (
    id             INTEGER PRIMARY KEY CHECK (id = 1),
    enabled        INTEGER NOT NULL DEFAULT 0,
    mc_gate_passed INTEGER NOT NULL DEFAULT 0,
    updated_at     TEXT
);

INSERT OR IGNORE INTO autotrade_state (id, enabled, mc_gate_passed) VALUES (1, 0, 0);
