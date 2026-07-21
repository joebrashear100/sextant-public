# Blocked / deferred register

What is **not** done after the live-spine build-out, and why. Split into work
blocked on something external to this repo/environment (cannot be faked here) and
in-scope code work deferred for sequencing/budget. Kept explicit so "complete the
repo" is not mistaken for "everything in the roadmap is live."

## Blocked on external dependencies (cannot be done in this environment)

| Item | Stories | Why it's blocked |
|---|---|---|
| **Prefect Cloud orchestration** | FF-0112–0116 | No Prefect Cloud account/runtime here. **Interim scheduler shipped:** `.github/workflows/discovery.yml` runs `finforge autopilot` on a weekday cron (ADR-0012); Prefect Cloud remains the Phase-4 target. |
| **Hosted evidence DB / state persistence** | FF-0125–0126 | No hosted DB. The discovery cron persists state (kill switch, open positions, dedup) by **committing `data/evidence.db` back to the branch** — a deliberate interim until off-repo DB hosting exists. |
| **AWS S3 / Litestream disaster recovery** | FF-0125–0126 | No AWS account. Local gzipped snapshot exists; off-site replication needs cloud infra. |
| **CopilotFin side-by-side + migration** | FF-0064–0069 | The CopilotFin *source* system is not in this environment, so the 14-day agreement run and the data migration cannot be executed. |
| **MkDocs site hosting** | FF-0140 | Docs are authored; publishing a hosted site needs a deploy target. |
| **Pen-test / secret-rotation / restore drills** | FF-0128, FF-0130, FF-0131 | Calendar/operational exercises, not code. |
| **Live ClinicalTrials.gov ingestion** | FF-0030 (live) / FF-0144 | The CT.gov v2 API is keyed by *sponsor*, not ticker; needs a ticker↔sponsor resolver (FF-0144). Kept fixture-only rather than guessing the sponsor. |
| **Live openFDA catalyst ingestion** | FF-0029 (live) | openFDA serves historical labels/adverse-events — it has **no forward PDUFA/catalyst-calendar endpoint**. Live catalysts need a curated source; not faked. |
| **Live Anthropic / Alpaca runtime deps** | — | `anthropic`+`instructor` (live LLM) and `ALPACA_*` keys (live paper orders) are required at runtime but not added to the default `uv sync` (lockfile/CI kept untouched). The e2e/live environment installs/sets them. |

## Best-effort / fragile (built, but not robust — multi-track, ADR-0011)

| Item | Connector | Why it's fragile |
|---|---|---|
| **Index inclusions / reconstitutions** | `providers/index_events` | S&P DJI / MSCI / FTSE Russell publish announcements as **HTML press pages with no free structured API**. The scraper extracts the embedded `(EXCHANGE: TICKER)` + effective date with a narrow regex; a site redesign breaks it (fail-soft: returns `[]`, logged, never crashes). |
| **Non-FDA regulators (FERC/NRC/EMA/FAA/MHLW)** | `providers/regulatory_events` | Each agency has a bespoke public listing, **no common free API**. The scraper parses each page and resolves a small curated company→ticker map; unresolved mentions and layout drift are skipped + logged. |
| **Court / antitrust party→ticker** | `providers/courtlistener` | CourtListener (free REST v4) is solid, but it keys on case *parties*, not tickers — driven by a small curated map; unmapped tickers yield nothing rather than a guess. |
| **EDGAR CIK→ticker for FTS discovery** | `providers/edgar_events` | Cross-issuer full-text search resolves each hit's CIK to a ticker via `company_tickers.json`; non-equity / fund / foreign filers don't resolve and are skipped (logged). |
| **Per-track priors** | `orchestration/data/*_base_rates.csv` | Cited but **UNVALIDATED starting estimates** (merger completion, antitrust clearance, etc.); real calibration needs closed trades (FF-0072). |

## In-scope code, deferred (buildable here; not yet done)

| Item | Stories | Note |
|---|---|---|
| **Phase-3 data activations** | FF-0072/0075, FF-0094–0099, FF-0103/0104 | Backtest calibration over replay, behavior-detector wire-in to alerts, and regime-tag on recommendations/audit. Scaffolds exist; wiring is the remaining build (was plan PR-13). |
| **Physical relocation of legacy stub scorers** | part of FF-0141 | The `criterion_NN_*` modules are deprecation-marked and no longer drive the live decision (v2.0 does), but were not physically moved to `scorer/legacy/` — a ~24-file cosmetic move with no functional benefit now. |
| **Live SEC EDGAR breadth** | FF-0025 | 8-K listing via ticker→CIK→submissions is live; full 10-K/Q item extraction (EDGAR-CRAWLER) remains. |
| **Broader catalyst universe seed** | FF-0144 | **Partially resolved (ADR-0012):** `finforge refresh-universe` / `autopilot` now bulk-ingest cross-issuer catalysts from the live connectors (EDGAR FTS, CourtListener, the scrapers) into the store, so discovery screens a market-wide universe instead of only hand-seeded rows. Still partial: biotech has no free forward catalyst connector, and CIK→ticker / party→ticker resolution is curated/partial. |
