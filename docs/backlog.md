# Backlog

All stories use the format defined in `.claude/agents/tpo.md`. Stories are prioritized P0/P1/P2; effort sized S/M/L/XL (1d / 3d / 1wk / 2wk).

Status legend: ⏳ pending · 🟡 in-progress · ✅ done · 🚫 deferred

## Phase 1 — POC (Weeks 1–4)

### Sprint 1: Repo bootstrap, core types

#### FF-0001 — Create `core/` package

- **Phase:** POC · **Workstream:** T1 · **Priority:** P0 · **Effort:** M · **Status:** ⏳

**Story:** As a finforge developer, I want a `core/` package with Pydantic models for Fact, ScorecardRun, RuleCheck, Recommendation, TradingStateSnapshot, so that every other package has a typed contract to depend on.

**Acceptance criteria:**
- [ ] `packages/core/` exists with `pyproject.toml`, `src/finforge_core/`, `tests/`
- [ ] `models/` contains: `Fact`, `Quote`, `Filing`, `EarningsEvent`, `TrialUpdate`, `InsiderTransaction`, `AnalystAction`, `NewsItem`, `FundamentalMetric`, `ScorecardRun`, `CriterionScore`, `RuleCheck`, `Recommendation`, `Position`, `Trade`, `Lot`, `TradingStateSnapshot`
- [ ] All models pass `mypy --strict`
- [ ] 30+ hypothesis property tests pass
- [ ] Coverage on `core/` ≥ 90%

#### FF-0002 — Define `core/protocols.py`

- **Phase:** POC · **Workstream:** T1 · **Priority:** P0 · **Effort:** S · **Status:** ⏳

**Story:** As a developer, I want Protocols for Provider, Writer, Scorer, Agent, so that every package implements a common interface and substitution is mechanical.

**Acceptance criteria:**
- [ ] `Provider` Protocol: `fetch(symbol: str) -> list[Fact]`
- [ ] `Writer` Protocol: `write(fact: Fact) -> WriteResult`
- [ ] `Scorer` Protocol: `score(state: TradingStateSnapshot) -> CriterionScore`
- [ ] `Agent` Protocol: `run(state: TradingStateSnapshot) -> AgentResult`
- [ ] mypy clean

#### FF-0003 — Test scaffolding with hypothesis

- **Phase:** POC · **Workstream:** T1 · **Priority:** P0 · **Effort:** S · **Status:** ⏳

#### FF-0004 — ADR-0002: Pydantic models locked

- **Phase:** POC · **Workstream:** T1 · **Priority:** P1 · **Effort:** S · **Status:** ✅ (filed in Phase 0)

#### FF-0005 — `cli/` package stub

- **Phase:** POC · **Workstream:** T1 · **Priority:** P0 · **Effort:** S · **Status:** ⏳

**Acceptance criteria:**
- [ ] `uv run finforge --version` returns project version
- [ ] `uv run finforge --help` lists subcommands

### Sprint 2: Evidence store + first provider

#### FF-0006 — `store/` package: SQLite schema, alembic init, first migration

- **Phase:** POC · **Workstream:** T2 · **Priority:** P0 · **Effort:** M · **Status:** ⏳

#### FF-0007 — `store/writers/facts.py` idempotent write by content hash

- **Phase:** POC · **Workstream:** T2 · **Priority:** P0 · **Effort:** M · **Status:** ⏳

#### FF-0008 — `providers/finnhub/`: quote fetch, retry, fixture-replay tests

- **Phase:** POC · **Workstream:** T3 · **Priority:** P0 · **Effort:** M · **Status:** ⏳

#### FF-0009 — `providers/yfinance/`: quote fetch for cross-check

- **Phase:** POC · **Workstream:** T3 · **Priority:** P0 · **Effort:** S · **Status:** ⏳

#### FF-0010 — `core/cross_check.py`: agreement check writing to `cross_checks` table

- **Phase:** POC · **Workstream:** T2 · **Priority:** P0 · **Effort:** M · **Status:** ⏳

#### FF-0011 — ADR-0003: Evidence store schema rationale

- **Phase:** POC · **Workstream:** T2 · **Priority:** P1 · **Effort:** S · **Status:** ✅ (filed in Phase 0)

### Sprint 3: First criterion + first analyst

#### FF-0012 — `scorer/criterion_08_catalyst_rich.py` (deterministic)

- **Phase:** POC · **Workstream:** T4 · **Priority:** P0 · **Effort:** M · **Status:** ⏳

#### FF-0013 — `providers/sec/` thin wrapper around EDGAR-CRAWLER for 8-K count

- **Phase:** POC · **Workstream:** T3 · **Priority:** P0 · **Effort:** M · **Status:** ⏳

#### FF-0014 — `agents/analysts/fundamentals.py`: first LLM agent, instructor + Claude Haiku

- **Phase:** POC · **Workstream:** T5 · **Priority:** P0 · **Effort:** L · **Status:** ⏳

#### FF-0015 — `prompts/fundamentals/v1.md`: prompt template versioned

- **Phase:** POC · **Workstream:** T5 · **Priority:** P0 · **Effort:** S · **Status:** ⏳

#### FF-0016 — `agents/analysts/` test scaffolding (LLM-response fixtures)

- **Phase:** POC · **Workstream:** T5 · **Priority:** P0 · **Effort:** M · **Status:** ⏳

### Sprint 4: LangGraph + view + POC review

#### FF-0017 — `orchestration/graphs/poc.py`: single-node graph

- **Phase:** POC · **Workstream:** T6 · **Priority:** P0 · **Effort:** L · **Status:** ⏳

#### FF-0018 — `orchestration/state.py`: TradingState type

- **Phase:** POC · **Workstream:** T6 · **Priority:** P0 · **Effort:** M · **Status:** ⏳

#### FF-0019 — LangGraph checkpointer writes to `agent_runs` table

- **Phase:** POC · **Workstream:** T6 · **Priority:** P0 · **Effort:** M · **Status:** ⏳

#### FF-0020 — `views/positions.py`: generates `views/positions.md` from DB

- **Phase:** POC · **Workstream:** T7 · **Priority:** P0 · **Effort:** M · **Status:** ⏳

#### FF-0021 — `cli/analyze.py`: `finforge analyze MNKD` end-to-end

- **Phase:** POC · **Workstream:** T1 · **Priority:** P0 · **Effort:** M · **Status:** ⏳

#### FF-0022 — `finforge trace <recommendation_id>`: walks provenance chain

- **Phase:** POC · **Workstream:** T1 · **Priority:** P0 · **Effort:** M · **Status:** ⏳

#### FF-0023 — POC review document + ADR updates

- **Phase:** POC · **Workstream:** T1 · **Priority:** P1 · **Effort:** S · **Status:** ⏳

---

## Phase 2 — MVP (Weeks 5–16)

### Sprints 5–6: Provider completion

#### FF-0024 — `providers/openbb/`

- **Phase:** MVP · **Workstream:** T3 · **Priority:** P0 · **Effort:** L · **Status:** ⏳

#### FF-0025 — `providers/sec/` full EDGAR-CRAWLER integration (10-K/Q/8-K item extraction)

- **Phase:** MVP · **Workstream:** T3 · **Priority:** P0 · **Effort:** L · **Status:** ⏳

#### FF-0026 — `providers/bigdata/`

- **Phase:** MVP · **Workstream:** T3 · **Priority:** P1 · **Effort:** M · **Status:** ⏳

#### FF-0027 — `providers/snaptrade/` with lot-level data

- **Phase:** MVP · **Workstream:** T3 · **Priority:** P0 · **Effort:** L · **Status:** ⏳

#### FF-0028 — `providers/copilot/` (Copilot MCP)

- **Phase:** MVP · **Workstream:** T3 · **Priority:** P0 · **Effort:** M · **Status:** ⏳

#### FF-0029 — `providers/fred/`

- **Phase:** MVP · **Workstream:** T3 · **Priority:** P0 · **Effort:** S · **Status:** ⏳

#### FF-0030 — `providers/ctgov/` (carry from CopilotFin)

- **Phase:** MVP · **Workstream:** T3 · **Priority:** P0 · **Effort:** M · **Status:** ⏳

#### FF-0031 — `providers/finance_toolkit/` for ratio calculations

- **Phase:** MVP · **Workstream:** T3 · **Priority:** P0 · **Effort:** M · **Status:** ⏳

#### FF-0032 — `config/providers.yaml` with rate limits, retry policies

- **Phase:** MVP · **Workstream:** T3 · **Priority:** P0 · **Effort:** S · **Status:** ⏳

### Sprints 7–8: Scorer completion

- **FF-0033** — `criterion_01_p_favorable` (LLM-judged) · M
- **FF-0034** — `criterion_02_payoff_asymmetry` (deterministic + LLM) · M
- **FF-0035** — `criterion_03_position_sizing` (deterministic) · S
- **FF-0036** — `criterion_04_invalidation_clarity` (LLM-judged) · M
- **FF-0037** — `criterion_05_thesis_specificity` (LLM-judged) · M
- **FF-0038** — `criterion_06_diversification_fit` (deterministic) · M
- **FF-0039** — `criterion_07_macro_alignment` (deterministic) · S
- **FF-0040** — `criterion_08_catalyst_rich` (deterministic, in POC) · ✅
- **FF-0041** — `criterion_09_liquidity` (deterministic) · S
- **FF-0042** — `criterion_10_management_quality` (LLM-judged) · L
- **FF-0043** — `criterion_11_valuation_check` (deterministic) · M
- **FF-0044** — `criterion_12_not_chasing` (deterministic) · S
- **FF-0045** — `scorer/aggregate.py` produces ScorecardRun from 12 criterion outputs · M
- **FF-0046** — Backtest stub: replay scorer over historical facts · M

### Sprints 9–10: Agent topology

- **FF-0047** — `agents/analysts/sentiment.py` · L
- **FF-0048** — `agents/analysts/news.py` · L
- **FF-0049** — `agents/analysts/technical.py` · L
- **FF-0050** — `agents/researchers/bull.py` · L
- **FF-0051** — `agents/researchers/bear.py` · L
- **FF-0052** — `agents/trader.py` (composer) · L
- **FF-0053** — Bull/Bear debate state machine in LangGraph · XL
- **FF-0054** — `debates` table; persistence + replay · M

### Sprints 11–12: Risk + Portfolio + Rule engine

- **FF-0055** — `rules/engine.py` + typed predicates for every rule in `rules.md` · L
- **FF-0056** — `agents/risk_manager.py`: per-trade rule checks · M
- **FF-0057** — `agents/portfolio_manager.py`: book-level checks (concentration, correlation, drawdown) · L
- **FF-0058** — `portfolio/correlation.py` + `factor_exposure.py` + `etf_overlap.py` · M
- **FF-0059** — `overrides` table + override audit logging · M
- **FF-0060** — Full LangGraph workflow: ingest → score → debate → trade → risk → portfolio → recommendation · L

### Sprints 13–14: Alerts + Views + Migration prep

- **FF-0061** — `alerts/` package: tiered (P0/P1/P2) ntfy delivery · M
- **FF-0062** — Port every alert from CopilotFin's `alert_check.py` (~200 alert types) · XL
- **FF-0063** — `views/catalysts.py`, `views/trade-log.py`, `views/scorecard-runs.py` · M
- **FF-0064** — `scripts/migrate_from_copilotfin.py`: ingest positions/catalysts/trade-log/lessons-learned · L
- **FF-0065** — Daily DB snapshot job → committed `evidence.db.snapshot.gz` · S

### Sprints 15–16: Side-by-side + Cutover

- **FF-0066** — Run `finforge` and `CopilotFin` side-by-side for 2 weeks · (calendar)
- **FF-0067** — Daily diff report comparing recommendations · M
- **FF-0068** — Resolve disagreements: bug or improvement? · M
- **FF-0069** — Cutover decision: CopilotFin → read-only · M
- **FF-0070** — Update `CLAUDE.md` with advisor routing for new schema · S

---

## Phase 3 — Enhancements (Weeks 17–28)

### P3-A: Backtest + EV calibration

- **FF-0071** — `backtest/replay.py`: walk facts table by `fetched_at`, replay scoring · L
- **FF-0072** — `backtest/calibration.py`: predicted P vs realized P · M
- **FF-0073** — `backtest/reports.py`: hit-rate per criterion, by phase, by sector · M
- **FF-0074** — First backtest run: scorecard over 2021–2026 · M
- **FF-0075** — Surface calibration deltas per criterion · S
- **FF-0076** — Per-criterion threshold tuning · M

### P3-B: Options/IV + 13F + Transcripts + Competitors

- **FF-0077** — `providers/yfinance_options/`: options chain ingestion · M
- **FF-0078** — `providers/tradier/` (sandbox tier): historical IV · M
- **FF-0079** — `scorer/iv_percentile.py`: IV vs trailing 252-day · S
- **FF-0080** — Alert variant: "IV percentile = N — elevated" · S
- **FF-0081** — `providers/sec_13f/`: quarterly fund holdings · L
- **FF-0082** — Smart-money alerts (Baker Bros / RA Capital / OrbiMed) · M
- **FF-0083** — `providers/transcripts/`: large-cap via foolcalls fork, small-cap via 8-K Item 2.02 · L
- **FF-0084** — sqlite-vec embedding of filings + transcripts · M
- **FF-0085** — `agents/researchers/` retrieval-augmented from vector store · M
- **FF-0086** — `providers/competing_studies/`: CT.gov peer scans per indication · M
- **FF-0087** — Hardcoded KOL conference calendar (ASH/ASCO/AACR/JPM) · S
- **FF-0088** — Hindenburg/Muddy Waters RSS scanner · S

### P3-C: Tax & Lots

- **FF-0089** — `lots` table + SnapTrade per-lot ingestion · M
- **FF-0090** — `tax/wash_sale.py`: 30-day check before sell rec · M
- **FF-0091** — `tax/lot_selection.py`: best lot for tax outcome · M
- **FF-0092** — `tax/quarterly_estimate.py`: RSU vest schedule + 1099 income · M
- **FF-0093** — `data/equity_comp.csv` schema + ingest · S

### P3-D: Behavioral detection

- **FF-0094** — `behavior/cooling_off.py`: 24h timer after >5% single-trade loss · S
- **FF-0095** — `behavior/overtrading.py`: rolling 30-day trade count vs baseline · S
- **FF-0096** — `behavior/loss_aversion.py`: held past written invalidation N days · M
- **FF-0097** — `behavior/anchoring.py`: refuse-to-sell-below-basis pattern · M
- **FF-0098** — `behavior/narrative_momentum.py`: adds correlated with news-keyword spikes · M
- **FF-0099** — P1 advisory routing for behavioral alerts · S
- **FF-0100** — `positions.md` parser additions for invalidation criteria · S

### P3-E: Sector / Macro intelligence + Regime overlays

- **FF-0101** — `data/biotech_kb.yaml`: per-spec MoA, target, IP, enrollment · L
- **FF-0102** — `data/fda_base_rates.csv`: historical approval % by indication/phase · M
- **FF-0103** — `regime/vix.py` + `xbi.py` + `fomc.py` + `yield_curve.py` · M
- **FF-0104** — Every alert tagged with regime_tag · M
- **FF-0105** — Scorer integrates base rates as criterion-1 anchor · M

### P3-F: Cost awareness + Goal expansion

- **FF-0106** — `_cost_tracker.py`: Anthropic SDK wrapper + free-tier counters · M
- **FF-0107** — `api_usage` table + daily digest · S
- **FF-0108** — `data/cash_optimization.json`: HYSA/T-bill/I-bond/FDIC · M
- **FF-0109** — `data/job_loss_runway.json`: runway from recurring + emergency fund · S
- **FF-0110** — `benefits_audit.py`: HSA/FSA/ESPP/match utilization · M
- **FF-0111** — `CLAUDE.md` split: `CLAUDE_CORE.md` + `CLAUDE_ROUTING.md` · S

---

## Phase 4 — Enterprise (Weeks 29–40)

### P4-A: Infrastructure migration

- **FF-0112** — Prefect Cloud account + first flow (alerts) · M
- **FF-0113** — Migrate every GH Actions cron to Prefect flow · XL
- **FF-0114** — Staging vs prod environment separation · M
- **FF-0115** — Deprecate `.github/workflows/*.yml` cron entries · S
- **FF-0116** — Flow integration tests · M

### P4-B: Multi-channel notifications

- **FF-0117** — `alerts/channels/pushover.py`: Pushover failover · M
- **FF-0118** — Health check + failover within 15min · M
- **FF-0119** — Channel preference per alert tier · S

### P4-C: SLOs + Observability

- **FF-0120** — Define SLOs · S
- **FF-0121** — Metrics emission via structlog + time-series sink · M
- **FF-0122** — SLO dashboard · M
- **FF-0123** — On-call rotation doc · S
- **FF-0124** — SLO violation alerts · M

### P4-D: Disaster recovery

- **FF-0125** — Daily DB snapshot to S3 (encrypted) · M
- **FF-0126** — WAL-mode + Litestream replication · M
- **FF-0127** — Documented restore procedure · S
- **FF-0128** — Quarterly restore drill · M

### P4-E: Security audit

- **FF-0129** — Threat model document · M
- **FF-0130** — Pen test scope (bandit + safety) · M
- **FF-0131** — Secret rotation runbook + first drill · S
- **FF-0132** — At-rest encryption audit · M
- **FF-0133** — Audit log review · S

### P4-F: Documentation completion

- **FF-0134** — `docs/architecture.md` final version · M
- **FF-0135** — `docs/runbooks/<workflow>.md` · L
- **FF-0136** — `docs/glossary.md` from `_terms.yaml` · S
- **FF-0137** — `docs/_templates/postmortem.md` + first postmortem · S
- **FF-0138** — `CHANGELOG.md` machine-readable + GH action enforcement · S
- **FF-0139** — `docs/onboarding.md` · M
- **FF-0140** — MkDocs site published · M

---

## Post-MVP — Scorecard v2.0 follow-ups

Surfaced while porting the canonical v2.0 Asymmetric Trade Scorecard into the engine (ADR-0007).
The v2.0 engine (`packages/scorer/asymmetric.py`) and `discover --rubric v2` landed additively;
the legacy 12-criterion stubs remain the default until FF-0141.

#### FF-0141 — Migrate MVP graph to v2.0 + deprecate stub scorers

- **Phase:** Post-MVP · **Workstream:** scorer/orchestration · **Priority:** P1 · **Effort:** L · **Status:** ⏳

**Story:** As a finforge maintainer, I want the MVP graph, `Recommendation`, and the scorecard views to use the v2.0 asymmetric scorecard, and the legacy `criterion_NN_*.py` stubs retired, so there is one real scoring system instead of two.

**Acceptance criteria:**
- [ ] MVP graph scores via `score_asymmetric`; `criterion_NN_*.py` removed or quarantined
- [ ] Aggregator no longer an unweighted mean of constants (or removed with the stubs)
- [ ] `ScorecardRun`/`CriterionScore` reconciled with the 0–3 / 1-each point shape
- [ ] All existing tests migrated; MVP graph tests green

#### FF-0142 — Connector-driven derivation for remaining v2.0 criteria

- **Phase:** Post-MVP · **Workstream:** orchestration/providers · **Priority:** P1 · **Effort:** L · **Status:** ⏳

**Story:** As an operator, I want `discover --rubric v2` to derive structural floor (cash/share), institutional tailwind (BTD/Priority Review), and a P(favorable) base-rate prior from live connectors, so fewer criteria depend on a manual `--judgments` overlay. See `docs/connector-criteria-coverage.md`.

**Acceptance criteria:**
- [ ] Floor derived from Financial Hub cash/share vs price
- [ ] Tailwind derived from OpenFDA/news BTD/Priority-Review signals
- [ ] P prior derived from FDA base rates + trial phase/outcome
- [ ] Each derivation unit-tested; overlay still overrides

#### FF-0143 — Compute Kelly fraction (criterion 10)

- **Phase:** Post-MVP · **Workstream:** scorer · **Priority:** P2 · **Effort:** M · **Status:** ⏳

**Story:** As a developer, I want the engine to compute the Kelly fraction from P, upside-to-target, and downside-to-floor, so criterion 10 stops requiring a hand-supplied value.

#### FF-0144 — Seed a broader real catalyst universe for discovery

- **Phase:** Post-MVP · **Workstream:** providers · **Priority:** P2 · **Effort:** M · **Status:** ⏳

**Story:** As an operator, I want discovery to screen a real multi-name biotech catalyst universe (ClinicalTrials sponsor → US-ticker resolution), not just the hand-seeded sample in `scripts/seed_connector_universe.py`.

#### FF-0145 — Reconcile copilotfin rubric docs + define mirror sync

- **Phase:** Post-MVP · **Workstream:** docs · **Priority:** P2 · **Effort:** S · **Status:** ⏳

**Story:** As a maintainer, I want `copilotfin:investments/binary-criteria.md` to defer to `scorecard.md` as the single source of truth, and a defined way to keep `nimbus-trade:docs/migrated/scorecard.md` in sync with it, so the rubric doesn't fork across repos.

---

## Live-spine build-out — status update (2026-06-30)

The following stories were **delivered** in the live end-to-end build (one PR each,
all gated green: ruff, ruff-format, mypy --strict, import-linter, bandit, pytest):

- ✅ **FF-0038/0039/0041/0043/0044** — real deterministic criteria (6 diversification,
  7 macro, 9 liquidity-as-dollar-volume, 11 valuation w/ PEG+EV/EBITDA, 12 distance-from-high)
  + a confidence-weighted aggregator.
- ✅ **FF-0141** — MVP graph + `Recommendation` decision derive from v2.0
  `score_asymmetric`; legacy stubs deprecation-marked (physical relocation deferred,
  see `blocked-register.md`); v2.0 surfaced in views/trace.
- ✅ **FF-0142** — connector-driven derivation of floor / tailwind / P-prior.
- ✅ **FF-0143** — Kelly fraction computed from P + upside + downside.
- ✅ **FF-0014** — live Anthropic LLM client behind `complete_typed` (ADR-0008).
- ✅ **FF-0025 (partial) / FF-0027** — live SEC EDGAR (8-K) + live FRED providers.

New stories filed and delivered:

#### FF-0146 — LLM judgment step → v2.0 overlay with provenance

- **Phase:** Post-MVP · **Workstream:** agents/orchestration · **Priority:** P1 · **Effort:** M · **Status:** ✅

**Story:** A `JudgmentAnalyst` produces the qualitative v2.0 inputs (P, floor,
mispricing, precedent/evidence/tailwind) with a recorded `*_basis` + `cited_fact_ids`;
`build_overlay_from_judgments` assembles the scorer overlay and persists each judgment
to `agent_runs`.

#### FF-0147 — In-repo paper broker + `finforge execute`

- **Phase:** Post-MVP · **Workstream:** orchestration/cli · **Priority:** P1 · **Effort:** M · **Status:** ✅

**Story:** `AlpacaBroker` (paper-only, asserted in code) implements
`execution.BrokerAdapter`; `finforge execute TICKER` sizes and (with `--live-paper`)
places one deployable trade. (ADR-0009.)

#### FF-0148 — Fully-automatic paper-trading loop

- **Phase:** Post-MVP · **Workstream:** orchestration/cli · **Priority:** P1 · **Effort:** L · **Status:** ✅

**Story:** `run_autotrade_cycle` / `finforge autotrade` runs gate → discover → judge →
re-score → concurrency rail → size → place → audit, behind the kill switch and Monte
Carlo gate, with every safety rail enforced in code. (ADR-0010.)

#### FF-0149 — Monte Carlo EV + risk-of-ruin go-live gate

- **Phase:** Post-MVP · **Workstream:** backtest · **Priority:** P1 · **Effort:** M · **Status:** ✅

**Story:** `simulate_strategy` reports terminal-equity/drawdown distributions,
risk-of-ruin, and a P-miscalibration stress test; `passes_go_live_gate` gates the
autotrade loop on positive EV and tolerable ruin under stress.

### Multi-track asymmetric-event discovery (ADR-0011)

#### FF-0150 — Track abstraction (registry + track-aware derivation)

- **Phase:** Post-MVP · **Workstream:** orchestration · **Priority:** P1 · **Effort:** M · **Status:** ✅

**Story:** `core.Track` + `TrackConfig`/`TRACK_CONFIGS` parameterize discovery and
derivation per asymmetric-event track; `BIOTECH` reproduces today's behavior
byte-for-byte (regression-gated).

#### FF-0151 — Per-track cited starting priors

- **Phase:** Post-MVP · **Workstream:** orchestration · **Priority:** P2 · **Effort:** S · **Status:** ✅

**Story:** posture-classified base-rate CSVs per track (merger/antitrust/court/
spinoff/index/bankruptcy/regulatory), marked EDITABLE and UNVALIDATED.

#### FF-0152 — EDGAR event connector (full-text-search spine)

- **Phase:** Post-MVP · **Workstream:** providers · **Priority:** P1 · **Effort:** M · **Status:** ✅

**Story:** `edgar_events` classifies issuer filings and runs EDGAR full-text
search for merger/tender/spinoff/bankruptcy catalysts (CIK↔ticker resolved).

#### FF-0153 — CourtListener connector

- **Phase:** Post-MVP · **Workstream:** providers · **Priority:** P2 · **Effort:** S · **Status:** ✅

**Story:** `courtlistener` surfaces pending court/antitrust rulings via the free
REST v4 API, party→ticker via a curated map (unmapped → skip).

#### FF-0154 — Best-effort scrapers (index + non-FDA regulators)

- **Phase:** Post-MVP · **Workstream:** providers · **Priority:** P2 · **Effort:** M · **Status:** ✅ (fragile, documented)

**Story:** `index_events` + `regulatory_events` scrape public listings fail-soft
(layout drift/fetch error → `[]`, logged). Documented fragile in blocked-register.

#### FF-0155 — Track-aware LLM judge prompts

- **Phase:** Post-MVP · **Workstream:** agents · **Priority:** P2 · **Effort:** S · **Status:** ✅

**Story:** six domain judge prompts; `JudgmentAnalyst(prompt_file=…)` and the
overlay builder select each ticker's prompt by its track.

#### FF-0156 — Multi-track discovery/autotrade/CLI + demo seeds

- **Phase:** Post-MVP · **Workstream:** orchestration/cli · **Priority:** P1 · **Effort:** M · **Status:** ✅

**Story:** `tracks` filter on discovery + autotrade (global concurrency rail);
`discover --track` / `autotrade --track`; `seed-demo` per-track examples.

### Automated discovery + full-auto paper trading (ADR-0012)

#### FF-0157 — Catalyst-universe ingestion bridge

- **Phase:** Post-MVP · **Workstream:** orchestration · **Priority:** P0 · **Effort:** M · **Status:** ✅

**Story:** `refresh_catalyst_universe` fans out across every track's cross-issuer
`discover()` connector (fail-soft) and writes via the idempotent `write_fact`,
widening the funnel top while the v2.0 quality screen stays unchanged. Closes the
"discovery only sees the hand-seeded store" gap (partially resolves FF-0144).

#### FF-0158 — Autopilot driver (MC gate runner + place)

- **Phase:** Post-MVP · **Workstream:** orchestration · **Priority:** P0 · **Effort:** M · **Status:** ✅

**Story:** `run_autopilot` = refresh → discover → build Monte-Carlo specs from the
deployable set → `simulate_strategy`/`passes_go_live_gate` → set the MC gate → run
one autotrade cycle. Computes the risk gate automatically; **never auto-arms the
kill switch** (human arms once). All existing rails unchanged.

#### FF-0159 — CLI: refresh-universe, autopilot, discover --json

- **Phase:** Post-MVP · **Workstream:** cli · **Priority:** P1 · **Effort:** S · **Status:** ✅

**Story:** `finforge refresh-universe`, `finforge autopilot` (writes a brief +
emits a summary alert), and machine-readable `discover --json`.

#### FF-0160 — Scheduled discovery workflow (GitHub Actions cron)

- **Phase:** Post-MVP · **Workstream:** infra · **Priority:** P1 · **Effort:** S · **Status:** ✅

**Story:** `.github/workflows/discovery.yml` weekday cron runs `finforge
autopilot`; judges only with `ANTHROPIC_API_KEY`, goes live-paper only with
`ALPACA_*` secrets (else dry-run), commits the brief + DB state back. The
in-environment scheduler until Prefect Cloud (FF-0112–0116).

> Remaining in-scope and externally-blocked work is tracked in
> [`blocked-register.md`](./blocked-register.md).
