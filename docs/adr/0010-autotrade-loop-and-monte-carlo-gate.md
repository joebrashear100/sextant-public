# 0010 — Fully-automatic paper-trading loop, gated by a Monte Carlo simulation

- **Status:** Accepted
- **Date:** 2026-06-30
- **Decider(s):** tech-lead, portfolio-architect, sr-architect, account owner

## Context

With scoring on v2.0, live data, an LLM judge, and an in-repo paper broker in
place, the final step is an automatic loop that discovers, judges, sizes, and
places trades without human confirmation — explicitly requested for the **paper**
account. Automating capital allocation demands rails that cannot be bypassed.

## Decision

Add `orchestration/autotrade.py::run_autotrade_cycle` — one cycle of **gate →
discover → judge → re-score → concurrency rail → size → place → audit** — with
every rail enforced in code:

1. **Kill switch + Monte Carlo gate** are read from `autotrade_state` (both
   default OFF) and checked first; either off is a no-op.
2. **v2.0 Stage-3/Stage-4 gates** live inside `score_asymmetric`; the loop only
   acts on `deployable`, so they cannot be bypassed.
3. **Concurrency rail**: never exceed `max_concurrent_binaries` (<= 2).
4. **$2,000 single-position cap** via `plan_entry` + the broker assert.
5. **Paper-only** broker; **dry-run** default.
6. **Full audit/provenance** to `orders` / `autotrade_runs` (and `agent_runs`
   for each judgment).

The **Monte Carlo simulator** (`backtest/montecarlo.py`, FF-0149) is the go-live
gate: `passes_go_live_gate` requires positive EV *and* tolerable risk-of-ruin
that survive a probability-miscalibration stress test. The loop runs one cycle
per call (external cron schedules it); there is no in-process daemon, so the
kill switch and gate are re-read every cycle.

## Options considered

1. **In-repo single-cycle loop + external scheduler (selected).** No new infra;
   testable; the kill switch/gate are honoured on every invocation.
2. **Prefect-driven flow.** The eventual Phase-4 target (FF-0112–0116), but
   Prefect Cloud is not available in this environment — deferred.
3. **Always-on daemon.** Harder to test and to kill; rejected.

## Consequences

- Positive: the discover→judge→place loop is closed, deterministic in tests
  (fake broker + fixture judge), and conservative by construction (dual-default
  OFF, paper-only, capped, Monte-Carlo-gated).
- Negative: scheduling is left to cron/external timers until the Prefect
  migration; the Monte Carlo gate quantifies risk under supplied inputs but does
  not validate them (real calibration needs closed trades, FF-0072).
- Neutral: the LLM judge step is opt-in (`--judge`); without it the loop scores
  on mechanical derivation + any explicit overlay.
