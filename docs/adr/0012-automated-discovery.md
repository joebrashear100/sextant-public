# 0012 — Automated discovery + full-auto paper trading (autopilot)

- **Status:** Accepted
- **Date:** 2026-06-30
- **Decider(s):** account owner, tech-lead, portfolio-architect

## Context

Discovery was real but **dormant and starved**:

1. **No schedule.** `run_autotrade_cycle` runs one cycle per call; nothing called
   it on a cadence (Prefect Cloud is environment-blocked, FF-0112–0116).
2. **A starved funnel.** `discovery._binary_universe` only screens catalysts
   *already in the store*, and the only writers were per-ticker `finforge ingest`
   and the synthetic `seed-demo`. The multi-track connectors (ADR-0011) could
   find catalysts *across the whole market* via `discover()`, but **nothing
   called them** — so the store held a handful of hand-seeded rows and discovery
   surfaced a handful of candidates (FF-0144).
3. **Two switches left the loop a no-op.** Placement requires the **kill switch**
   *and* the **Monte Carlo go-live gate**; nothing computed the gate.

The owner asked for discovery to run automatically and surface **more than a
handful a quarter without lowering quality** — and, since the account is paper,
to **actually place** rather than just brief.

## Decision

Add the missing **bridge**, the missing **gate runner**, and a **scheduler**,
without touching the v2.0 scoring engine or any safety rail:

- **`orchestration/ingestion.py` `refresh_catalyst_universe`** — fans out across
  every track's cross-issuer `discover()` connector, **fail-soft** (a raising
  source is logged and skipped, never aborts the run), and writes each catalyst
  via the idempotent `write_fact`. This widens only the *top* of the funnel; the
  quality screen (≥7/12, Stage-3 disqualifiers, Stage-4 liquidity filters) is
  unchanged. Biotech has no connector here (no free forward FDA calendar) and
  keeps using per-ticker ingest / seeds.
- **`orchestration/autopilot.py` `run_autopilot`** — the driver the scheduler
  runs: refresh → discover (unchanged screen, optional reused judge overlay) →
  build Monte-Carlo specs from the deployable set → `simulate_strategy` /
  `passes_go_live_gate` → set `mc_gate_passed` → run one autotrade cycle on the
  paper broker. Every rail ($2k cap, ≤2 concurrent, paper-only broker, audit)
  holds unchanged.
- **CLI**: `finforge refresh-universe`, `finforge autopilot`, and a
  machine-readable `discover --json`.
- **`.github/workflows/discovery.yml`** — a weekday-morning cron (the
  in-environment scheduler, mirroring `nightly.yml`). It degrades safely: the LLM
  judge runs only when `ANTHROPIC_API_KEY` is present; it goes `--live-paper`
  only when the `ALPACA_*` secrets exist and the run asks for it, else dry-run.
  It commits the brief and the evidence DB back to the branch so state survives
  between runs.

### The safety line: gate automatically, never auto-arm
Autopilot **computes the risk gate automatically** (no human needed) but
**never flips the kill switch**. A human arms it once (`finforge autotrade
--enable`) — a deliberate "go live on paper" — and only then does the cron place
hands-off. Auto-re-arming on every run would mean a human pressing *stop* gets
overridden next morning, defeating the emergency switch. Until armed, autopilot
is an honest no-op that reports how many trades *would* have placed.

## Options considered

1. **Bridge + autopilot + GitHub-Actions cron (selected).** Uses what exists; no
   engine fork; the scheduler is in-environment and free.
2. **Surface-only daily brief, no placement.** Rejected — the owner explicitly
   wants the paper account to trade, not just receive a list.
3. **Auto-arm the kill switch each run.** Rejected — erodes the one manual
   emergency stop on a system that places orders.
4. **Prefect Cloud now.** Rejected — no account/runtime here (stays the Phase-4
   migration); GitHub Actions cron is the honest interim.

## Consequences

- Positive: discovery runs on a cadence and screens a genuinely market-wide
  universe; quality is unchanged (same rubric/filters); placement is automatic on
  paper once armed, with the MC gate as an automatic risk check.
- Negative/honest: the scrapers stay **fragile** (fail-soft + logged); CIK→ticker
  and party→ticker resolution is partial; per-track priors are **unvalidated**
  (FF-0072); the EDGAR `discover()` resolves tickers via a live company-tickers
  fetch, so it is not fully offline even in fixture mode (the bridge's fail-soft
  catches it). State persistence is via **committing the evidence DB to the
  branch** (interim until hosted DB, FF-0125–0126). Scheduled workflows only fire
  from the default branch — exercise on a feature branch with `workflow_dispatch`.
- Neutral: without the LLM judge overlay, few candidates clear ≥7/12 on
  mechanical data alone — so a live cron that *places* generally wants
  `ANTHROPIC_API_KEY` set; absent it, autopilot still runs and briefs.
