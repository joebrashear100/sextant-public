# 0013 — Forward outcome grading & reconciliation

- **Status:** Accepted
- **Date:** 2026-07-01
- **Decider(s):** tech-lead, sr-architect, portfolio-architect

## Context

The loop placed paper orders but could not answer its own defining question —
*does the framework find an edge?* Two independent gaps:

1. `run_autotrade_cycle` and `finforge execute` computed a fresh
   `AsymmetricScorecard` (and its `AsymmetricInputs.p_favorable`) for every
   placement, then **discarded both**: `write_order` was called without
   `scorecard_run_id`, and the scorecard was never persisted from those paths.
   "When it said P=0.72, how often did it win?" was structurally unanswerable.
2. The store recorded order *intent* only (status at submit time). No fills, no
   exits, no realized P&L, no catalyst resolution — and
   `calibration_report()` was a stub (FF-0072).

## Decision

Close the prediction → outcome loop with three pieces:

- **Migration `0004_outcomes.sql`** — `order_outcomes` (prediction half
  denormalized at trade time: `predicted_p`, upside/downside legs,
  `predicted_ev_pct`, criterion snapshot in `order_criterion_scores`; realized
  half filled by reconciliation; `catalyst_resolution` + `outcome_status`
  state machines) plus `v_closed_outcomes` / `v_criterion_hits` views.
  Denormalization is deliberate: the loop re-scores every cycle, so grading
  must join against what the card said **at trade time**, or the Brier score
  lies.
- **`orchestration/order_prediction.py`** — `record_order_prediction` persists
  the scorecard run (reusing `write_asymmetric_scorecard`) and the prediction
  row in one call, wired into `autotrade.py` and `cli execute` at placement
  (live-paper placements only; dry-runs produce nothing gradable). Lives in
  orchestration because import-linter forbids store → scorer (same reasoning
  as `persistence.py`).
- **`orchestration/reconcile.py` + `brokers/alpaca_read.py`** — a poll-based,
  read-only reconciliation pass (fills → opens, terminal-unfilled → void +
  rail release, position-book diffs → closes with realized P&L from FILL
  activities, catalyst-date-aware resolution grading at ±2% threshold), all
  fail-soft per order. `AlpacaReadClient` mirrors `alpaca.py`'s paper-pin and
  `_get` test seam exactly and has **no order-placing code path**.
- **`backtest/calibration.py` (real)** — per-criterion hit-rate, Brier score,
  predicted-vs-realized decile curve, and an edge summary (avg predicted EV vs
  avg realized P&L), reading graded outcomes directly from the store (backtest
  already depends on finforge-store; no new import edge). An honesty guard
  withholds the report below `min_sample` resolved trades.

## Options considered

1. **Live join to `asymmetric_scorecard_runs` instead of denormalizing** —
   fewer columns, but the run table is re-writable by design (idempotent
   `run_id` upserts), so a later re-score could silently rewrite history under
   a graded trade. Rejected: predictions must be immutable to grade honestly.
2. **Broker webhooks instead of polling** — lower latency, but adds a server,
   auth surface, and a daemon to a system whose philosophy is one-cycle-per-
   invocation (ADR-0010). Rejected: a post-close poll is enough for daily
   catalysts.
3. **Grade dry-run orders too** — more data sooner, but dry-runs never fill,
   so their "outcomes" would be synthetic market-data replays — that is the
   strategy lab's job, not the framework ledger's. Rejected.

## Consequences

- Positive: every placed paper trade now carries its immutable prediction and
  gets graded to a favorable/unfavorable/inconclusive resolution; calibration
  (FF-0072) is real; exits release the concurrency rail automatically.
- Negative: one more daily moving part (`finforge reconcile` must run after
  the close — see ADR-0014); Alpaca's FILL activities are trusted as the
  authoritative exit record.
- Neutral: `calibration_report()` changed signature (now takes the store);
  its single caller was a test, updated in the same change.

## Follow-ups

- ADR-0014 (local cron go-live) schedules the reconcile pass.
- Surface the report via `finforge view calibration` / `view outcomes` (WS-E).
- Once ≥30 resolved trades exist, revisit the ±2% resolution threshold.

## References

- FF-0072 (calibration), FF-0148 (autotrade loop), ADR-0009 (paper broker),
  ADR-0010 (one-cycle philosophy).
