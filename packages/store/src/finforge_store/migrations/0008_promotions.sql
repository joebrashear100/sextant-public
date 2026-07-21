-- 0008 — Real-money promotion ledger (the quadruple-gated last mile).
--
-- The 4-year machine's payoff is a shelf of FDR-CONFIRMED structures. Promoting one
-- to real money is a deliberate, human-gated act, recorded here. A row exists ONLY
-- after `finforge promote --live` verified all four gates (structure FDR-confirmed,
-- Monte-Carlo go-live gate passed, kill switch armed, typed confirmation phrase).
-- The live broker additionally refuses to construct unless a matching row exists
-- AND `FINFORGE_LIVE_MONEY=1` AND the kill switch is armed - so this ledger is one
-- of four independent locks, never a sole authority. Paper trading never touches it.

CREATE TABLE IF NOT EXISTS promotions (
    hypothesis_id  TEXT PRIMARY KEY REFERENCES hypotheses(hypothesis_id),
    tier           TEXT NOT NULL CHECK (tier IN ('paper_scaled', 'live_money')),
    armed_by       TEXT NOT NULL,   -- who ran the promotion (audit)
    armed_at       TEXT NOT NULL    -- ISO timestamp of the promotion
);
