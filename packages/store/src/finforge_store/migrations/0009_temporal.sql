-- Point-in-time correctness (ADR-0031): a compound index for the as_of query
-- pattern, and survivorship-safe universe tracking.

CREATE INDEX IF NOT EXISTS idx_facts_ticker_observed_at ON facts(ticker, observed_at);

CREATE TABLE IF NOT EXISTS securities_history (
    security_id TEXT PRIMARY KEY,          -- = f"{ticker}:{active_from}"
    ticker TEXT NOT NULL,
    cik TEXT,
    active_from TEXT NOT NULL,             -- ISO-8601 UTC; when this ticker became tradeable
    active_to TEXT,                        -- ISO-8601 UTC; NULL = still active
    delisted_reason TEXT,                  -- e.g. 'acquired', 'bankruptcy', 'went_private'
    renamed_to TEXT                        -- the successor ticker, if this period ended via a rename
);

CREATE INDEX IF NOT EXISTS idx_securities_history_ticker ON securities_history(ticker);
CREATE INDEX IF NOT EXISTS idx_securities_history_active_from ON securities_history(active_from);
