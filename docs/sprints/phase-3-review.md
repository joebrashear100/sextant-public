# Phase 3 Review (Enhancements — partial)

**Window:** Phase 3 / Sprints 17–28 (compressed; many items scaffolded earlier)
**Status:** ✅ CORE ENHANCEMENTS DELIVERED; deeper data-dependent work documented for in-place expansion

## What we built (this checkpoint)

### MVP graph (caught up after agents subagent finished)

`packages/orchestration/graphs/mvp.py` wires all agents end-to-end:
ingest → cross-check → 12-criterion score → 4 analysts (fundamentals, sentiment, news, technical) → bull/bear → trader → risk_manager → portfolio_manager → final Recommendation. Every step persists to the evidence store (facts, scorecard_runs, criterion_scores, agent_runs, rule_checks, recommendations). `finforge analyze --graph mvp` is the user-facing entrypoint.

### P3-A: Backtest engine

- `replay_facts_at(store, ticker, as_of)` — time-travel fact filter (the building block for proper time-traveled scoring).
- `iter_history` + `replay_scoring` — replay over already-persisted scorecard runs.
- `calibration_report` — typed report scaffold; full impl FF-0072 joins closed Trades to ScorecardRuns.

### P3-D: Behavioral detection (full set)

- `cooling_off` (L-001) — 24h timer after sell-with-loss
- `overtrading` (L-004) — 30d count vs 180d baseline
- `loss_aversion` (L-002) — median holding-period asymmetry winners vs losers
- `anchoring` (L-002 / L-005) — Phase 3 stub; wires when typed invalidation thresholds land
- `narrative_momentum` (L-003) — Phase 3 stub; wires when news provider lands

### P3-E: Sector / Macro intelligence + Regime overlays

- `regime/tag.py` — VIX + 2y/10y spread → regime label (`risk_on` / `neutral` / `risk_off` / `unknown`)
- `data/biotech_kb.yaml` — per-ticker therapeutic / IP / enrollment context (MNKD seeded)
- `data/fda_base_rates.csv` — historical approval % by indication / phase
- `data/cash_optimization.json` — HYSA / T-bill / I-bond / MMF table for cash recs
- `data/job_loss_runway.json` — emergency-fund runway template
- `data/equity_comp.csv` — RSU vest schedule template

### P3-C: Tax & lots (already shipped in MVP)

- `tax/wash_sale.py` — IRS Section 1091 ±30-day check
- `tax/lot_selection.py` — HIFO + tax-aware lot ranking

### P3-F partial

- Reference data files for cash optimization, job-loss runway, equity comp — these
  are read-only inputs for Phase 4 reporting flows.

## What's deferred (intentionally, to keep this checkpoint scoped)

Real implementations of these need data we don't have in this environment:

| Item | Workstream | Blocker / what's needed |
|---|---|---|
| FF-0072 calibration on real trades | P3-A | A non-trivial closed-trades dataset; current `trades` table is empty |
| FF-0077 options chain ingestion | P3-B | Tradier sandbox real fetch; fixture-mode emits IV summary already |
| FF-0081 13F holdings | P3-B | SEC 13F crawler; pattern is the same as 8-K provider |
| FF-0083 transcripts | P3-B | foolcalls fork or commercial transcript provider |
| FF-0085 RAG over filings + transcripts | P3-B | sqlite-vec embeddings + transcript corpus |
| FF-0086 competing studies | P3-B | CT.gov peer-scan logic (extension of `providers/ctgov`) |
| FF-0089 lots ingestion via SnapTrade | P3-C | SnapTrade live-mode call; fixture is account-scoped |
| FF-0094..FF-0098 "real" behavioral wiring | P3-D | Position invalidation as typed thresholds (FF-0100); news keyword spikes |
| FF-0103 FOMC + yield-curve overlays in regime | P3-E | FOMC calendar (hardcoded annual seed) |
| FF-0105 base-rate-anchored criterion 1 | P3-E | Wire `data/fda_base_rates.csv` into `criterion_01_p_favorable` |
| FF-0106 cost tracker (Anthropic SDK wrapper) | P3-F | Live Anthropic client (FF-0014 expansion) |

These are not silently dropped — each has a typed scaffold + an ADR-quality docstring telling the next implementer where to wire it in.

## Quality gates

- **354 tests pass** (vs 1000 target by phase end; remaining items above account for the gap)
- **mypy --strict clean** across 15 packages
- **ruff clean**
- **import-linter clean** (3 contracts)
- **No new dependencies** (pure-Python statistics for loss_aversion median; existing httpx/pydantic/structlog elsewhere)

## CLI capabilities (current)

```
finforge version
finforge diagnose
finforge ingest <ticker> [--providers finnhub,yfinance,sec,...] [--db ...]
finforge score <ticker> [--db ...]
finforge analyze <ticker> [--graph poc|mvp] [--correlation-id ...] [--db ...]
finforge trace <recommendation_id> [--db ...]
finforge view {positions|scorecards|catalysts|trade-log} [-o output] [--db ...]
```

## Next: Phase 4 (Enterprise)

Phase 4 work is operational: SLO definition + measurement, Prefect migration, multi-channel notification failover, disaster recovery drills, security audit. The next checkpoint completes Phase 4 P4-A (infrastructure migration scaffold) + P4-B (multi-channel) + P4-C (SLOs), plus the runbook completion (FF-0135) and changelog enforcement (FF-0138).
