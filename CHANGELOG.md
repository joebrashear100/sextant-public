# Changelog

All notable changes to finforge are recorded here. Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Headless `claude -p` judge backend (2026-07-01)

A second production LLM transport for the judge that needs no API key: it
shells out to the host's OAuth-authenticated Claude Code CLI. See ADR-0015.

- **CLI judge client:** `agents/_llm_cli.py` `ClaudeCliLLMClient` implements
  the existing `complete_typed` seam via stdlib `subprocess` (argv list,
  `shell=False`, 120 s timeout with kill, environment inheritance for OAuth).
  The child is restricted (`--permission-mode plan`, tools disallowed, never
  `--dangerously-skip-permissions`); output is schema-validated with one
  repair retry; the envelope's `total_cost_usd` gives `agent_runs` real cost
  where the SDK path reports none. In-process memo cache per
  (agent, ticker, prompt digest).
- **Selection:** `FINFORGE_JUDGE_BACKEND=claude_cli` opts in via
  `get_llm_client()`; `FINFORGE_FIXTURE_MODE=1` always forces the fixture
  client, so CI never shells out. The SDK path (ADR-0008) is unchanged and
  remains the default.
- **Judge volume cap:** `build_overlay_from_judgments` judges at most
  `FINFORGE_JUDGE_MAX_TICKERS` (default 12) tickers per cycle, logging what it
  drops; overflow falls back to mechanical defaults.

### Automated discovery + full-auto paper trading (2026-06-30)

Made discovery run automatically and actually place on paper, by closing two gaps
without touching the scoring engine or any safety rail. See ADR-0012.

- **Ingestion bridge (FF-0157):** `orchestration/ingestion.py`
  `refresh_catalyst_universe` fans out across every track's cross-issuer
  `discover()` connector — fail-soft (a dead source logs + skips, never aborts) —
  and writes each catalyst via the idempotent `write_fact`. Widens the funnel top;
  the v2.0 quality screen (≥7/12, Stage-3/4) is unchanged. Partially resolves the
  hand-seeded-universe limit (FF-0144).
- **Autopilot driver (FF-0158):** `orchestration/autopilot.py` `run_autopilot` =
  refresh → discover → build Monte-Carlo specs from the deployable set →
  `simulate_strategy`/`passes_go_live_gate` → set the MC gate → run one autotrade
  cycle on the paper broker. The risk gate is computed automatically; the **kill
  switch is never auto-armed** (a human arms it once — until then it is an honest
  no-op reporting what *would* have placed). All rails ($2k, ≤2 concurrent,
  paper-only, audit) unchanged.
- **CLI (FF-0159):** `finforge refresh-universe`, `finforge autopilot` (writes a
  brief + emits a summary alert), and machine-readable `discover --json`.
- **Scheduler (FF-0160):** `.github/workflows/discovery.yml` weekday cron runs
  `autopilot`; judges only with `ANTHROPIC_API_KEY`, goes live-paper only with
  `ALPACA_*` secrets (else dry-run), commits the brief + DB state back. The
  in-environment scheduler until Prefect Cloud (FF-0112–0116).
- **Honest limits:** scrapers stay fragile (fail-soft); priors stay unvalidated;
  EDGAR `discover()` resolves tickers via a live fetch (not fully offline; caught
  by fail-soft); state persists by committing `data/evidence.db` to the branch
  (interim until hosted DB). All in `docs/blocked-register.md`.

### Multi-track asymmetric-event discovery (2026-06-30)

Generalized discovery/derivation from biotech-first to **all seven tracks** the
v2.0 scorecard already supports — without touching the scoring engine. Biotech
behavior is byte-identical (regression-gated). See ADR-0011.

- **Track abstraction:** `core.Track` enum + new `CatalystType` values;
  `orchestration/tracks.py` `TrackConfig` + `TRACK_CONFIGS` registry. `BIOTECH`
  reuses the original functions verbatim (FF-0150).
- **Per-track cited priors:** `merger/antitrust/court/spinoff/index/bankruptcy/
  regulatory _base_rates.csv`, posture-classified from catalyst notes, all marked
  EDITABLE/UNVALIDATED (FF-0151).
- **Discovery connectors:** `edgar_events` (EDGAR full-text-search spine for
  merger/tender/spinoff/bankruptcy, FF-0152), `courtlistener` (court/antitrust,
  FF-0153), and best-effort fail-soft scrapers `index_events` +
  `regulatory_events` (FF-0154, documented fragile).
- **Track-aware judge:** six new domain judge prompts; the judge picks each
  ticker's prompt from its track (FF-0155).
- **Wiring:** `discover --track` / `autotrade --track`, a `tracks` filter on the
  autotrade cycle (global concurrency rail preserved), and `seed-demo` per-track
  example seeders (FF-0156). Suite 484 → 511.
- **Honest limits:** Stage-4 filters (US common stock, ADV ≥ $5M, no options)
  naturally narrow cross-track candidates to long-stock expressions; scrapers are
  fragile; priors are unvalidated. All in `docs/blocked-register.md`.

### Live spine — make it actually work end-to-end (2026-06-30)

Drove the repo from "scaffolded + fixture-tested" to a live, end-to-end system
with a fully-automatic (paper) discover → judge → place loop. Each item shipped as
its own gated change (ruff, ruff-format, mypy --strict, import-linter, bandit,
pytest); suite grew 405 → 473.

- **Scoring is real:** confidence-weighted aggregator + real deterministic
  criteria (6/9/11/12); the MVP graph + `Recommendation` now derive from the v2.0
  `score_asymmetric` rubric (FF-0141, ADR-0007), surfaced in views/trace.
- **Live data:** live SEC EDGAR (8-K) + FRED providers, fixture-first preserved
  (FF-0025/0027). ctgov/openFDA documented-blocked (`docs/blocked-register.md`).
- **Derivation + Kelly:** connector-driven floor/tailwind/P-prior (FF-0142);
  Kelly computed from P + upside + downside (FF-0143).
- **Live brain:** Anthropic LLM client behind `complete_typed` (FF-0014,
  ADR-0008); a `JudgmentAnalyst` produces the qualitative overlay with provenance
  (FF-0146).
- **Closed loop:** in-repo paper-only `AlpacaBroker` + `finforge execute`
  (FF-0147, ADR-0009); Monte Carlo EV/risk-of-ruin go-live gate (FF-0149); the
  `finforge autotrade` loop with kill switch, MC gate, concurrency rail, $2k cap,
  dry-run default, and full audit (FF-0148, ADR-0010).

### Phase 4 — Enterprise (✅ partial complete; live-infra items documented)

- P4-B: PushoverChannel + HealthMonitor (consecutive-failure failover after 3 misses).
- P4-C: docs/slos.md with 7 SLOs + SLI implementation map + error-budget policy.
- P4-D: scripts/snapshot_db.py + .github/workflows/snapshot.yml + restore runbook.
- P4-E: docs/security.md threat model (8 typed threats, controls, annual review).
- P4-A: scripts/prefect_flows.py — flow scaffold with try/except for Prefect import.
- P4-F: docs/onboarding.md, completed runbook set (morning-brief, alert-check, db-snapshot).
- 360 tests pass; all gates clean.

### Phase 3 — Enhancements (✅ partial complete; data-dependent items documented)

- MVP graph at `packages/orchestration/graphs/mvp.py` wires all agents:
  ingest → cross-check → 12-criterion score → 4 analysts → bull/bear →
  trader → risk_manager → portfolio_manager → recommendation.
- `finforge analyze --graph mvp` exposes the full MVP pipeline.
- 6 MVP graph tests verify end-to-end + idempotency + provenance + agent_run +
  rule_check persistence.
- Backtest: `replay_facts_at` time-travel filter; iter_history / replay_scoring;
  calibration_report scaffold.
- Behavior detectors: full set (cooling_off, overtrading, loss_aversion +
  anchoring/narrative_momentum stubs documented as Phase-3 wiring points).
- Reference data: biotech_kb.yaml, fda_base_rates.csv, cash_optimization.json,
  job_loss_runway.json, equity_comp.csv.
- 354 tests pass; mypy --strict clean across 15 packages; ruff clean;
  import-linter clean.

### Phase 2 — MVP core (✅ complete; side-by-side + cutover deferred)

- 8 new providers: openbb, fred, ctgov, openfda, snaptrade, copilot, finance_toolkit, tradier
- All 12 scorecard criteria implemented (deterministic + LLM-judged stubs)
- `aggregate_full_scorecard` runs all 12 in one call
- Agent topology: 4 analysts (fundamentals, sentiment, news, technical) + bull + bear researchers + trader composer + risk_manager + portfolio_manager
- `packages/rules/`: rule engine + 6 typed predicates (never_sell_voo, concentration_cap, invalidation_required, catalyst_window_block, cooling_off, overtrading_warn)
- `packages/portfolio/`: concentration, correlation, ETF overlap analytics
- `packages/alerts/`: typed Alert + AlertRouter + ntfy/stub channels
- CLI expanded: `finforge ingest`, `finforge score`, `view catalysts`, `view trade-log`
- Phase 3 scaffolds: backtest, tax (wash-sale + lot selection), behavior (cooling-off + overtrading detectors), regime (VIX/yield-curve overlay)
- Configs: providers.yaml, alerts.yaml, catalyst_keywords.yaml
- Migration script scaffold: scripts/migrate_from_copilotfin.py
- Docs: runbooks (template + morning-brief + alert-check), postmortem template, sprint-review template, glossary, _terms.yaml
- ADRs 0004 (fixture-replay default), 0005 (LangGraph deferred), 0006 (EconomicIndicator deferred)
- 343 tests pass; 91.34% coverage; mypy --strict clean across 15 packages; ruff clean; import-linter clean

### Phase 1 — POC (✅ complete)

- `core/`: Pydantic models, Protocols (Provider, Writer, Scorer, Agent), cross-check helper, structlog.
- `store/`: SQLite evidence store, migration runner, idempotent writers, provenance walker.
- `providers/`: finnhub, yfinance, sec (all fixture-replay first; live APIs gated to MVP).
- `scorer/`: criterion 8 (catalyst-rich, deterministic) + unweighted-mean aggregator.
- `agents/`: fundamentals analyst with typed Pydantic output and fixture-replay LLM client.
- `orchestration/`: POC graph (ingest → cross-check → score → analyst → compose).
- `views/`: positions, scorecard runs, trace renderers.
- `cli/`: `finforge analyze`, `finforge trace`, `finforge view`, `finforge diagnose`, `finforge version`.
- Tests: 91 passing, 92.44% coverage, mypy --strict clean, ruff clean.
- POC exit criteria all met (see `docs/sprints/poc-review.md`).

### Phase 0 — Pre-build

- Repository scaffold: workspace `pyproject.toml`, ruff/mypy/bandit config.
- Six SDLC subagent persona specs in `.claude/agents/`.
- CI workflow: lint + per-package mypy + import-linter + bandit + pytest with 85% coverage gate.
- Pre-commit hooks: `detect-secrets`, `gitleaks`, `ruff`, `mypy`, `bandit`.
- ADRs 0001 (monorepo + uv), 0002 (Pydantic v2), 0003 (sqlite-vec).
- Backlog seeded with 140 `FF-NNNN` stories across 4 phases.
- Roadmap with phase-to-date mapping.

[Unreleased]: https://github.com/joebrashear100/nimbus-trade/compare/HEAD...HEAD
