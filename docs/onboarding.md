# Onboarding - taking over sextant

If someone other than Joe needs to run sextant tomorrow, this is what they need to know.

## 1-minute summary

sextant is a point-in-time-correct, agentic real-money trading system, built as a
capability test (profit/loss is not the point — see `README.md`). It discovers candidate
trade structures, places them on paper through risk gates, grades every outcome,
meta-learns which *structures* pay, evolves its own strategy population, controls for
multiple testing, and surfaces a ranked shelf of confirmed edges - with a deliberate,
seven-gated human path to real money. The defining property: every claim is measurable,
every rule is enforceable in code, every prediction is graded, and nothing fools itself.

The repo (`~/sextant`, `joebrashear100/sextant`) is single-tenant (one user) and runs
locally, driven by local cron (ADR-0014, inherited). The autonomous loop is paper-only.
This repo was forked from `nimbus-trade` — see `docs/adr/0030-fork-from-nimbus-trade.md`.

## First 30 minutes

```bash
git clone https://github.com/joebrashear100/sextant
cd sextant
uv sync --all-packages --dev
uv run finforge --version
uv run pytest -q                         # 772 tests should pass, coverage >= 85

# One full fixture-mode cycle (no network, no keys):
FINFORGE_FIXTURE_MODE=1 uv run finforge hypothesize --db /tmp/ff.db
FINFORGE_FIXTURE_MODE=1 uv run finforge autopilot   --db /tmp/ff.db
FINFORGE_FIXTURE_MODE=1 uv run finforge reconcile   --db /tmp/ff.db
uv run finforge view shelf --db /tmp/ff.db
```

If those run, you have onboarded enough to debug.

## The daily loop (what the cron does)

```
hypothesize   generate + evolve structured hypotheses
    -> autopilot    discover, risk-gate (Monte-Carlo + kill switch + $2k cap), place on paper, attribute
    -> reconcile    grade outcomes, recalibrate priors + structure edge, FDR-confirm, flag decay, back up
```

The kill switch is never auto-armed. `finforge autopilot` reports what *would* place until
someone arms it with `finforge autotrade --enable`. See
`docs/runbooks/go-live-paper.md`.

## Command surface

- **Loop:** `hypothesize`, `autopilot`, `reconcile`, `autotrade`, `discover`, `execute`.
- **Per-ticker spine:** `analyze <TICKER>`, `trace <id>`, `score`, `ingest`.
- **Learning + payoff:** `ingest-lab`, `view <kind>`, `promote --live <id>`.
- **Ops:** `diagnose` (quick), `doctor` (deep watchdog), `audit` (structural integrity -
  ADR-0032), `version`, `refresh-universe`, `seed-demo`, `factor-backtest` (long-horizon
  Sharpe/t-stat walk-forward for the factor sleeve - ADR-0036, a dedicated command since
  it walks calendar history, not a `view`).
- **View kinds:** `structure-edge`, `confirmed`, `decay`, `shelf`, `hypotheses`,
  `outcomes`, `calibration`, `priors`, `positions`, `catalysts`, `scorecard_runs`,
  `trade_log`, `trace`, `capacity` (observational rolling-ADV tags - ADR-0033, not
  a gate), `factor-tilt` (point-in-time value/momentum/quality/size snapshot - ADR-0036,
  also not a gate).

## Key files to read in order

1. `README.md` - what sextant is and why, the daily loop
2. `docs/adr/0030-fork-from-nimbus-trade.md` - why this repo exists, what's inherited
3. `docs/roadmap.md` - inherited state + the six-phase build-out plan
4. `docs/architecture.md` - topology + enforced dependency direction + what's coming
5. `docs/adr/0022-meta-hypothesis-generator.md` and `0023`-`0029` (inherited) - how the
   underlying machine was built
6. `docs/migrated/scorecard.md`, `rules.md` - the underlying financial framework
7. `docs/runbooks/go-live-paper.md`, `alert-check.md`, `db-snapshot.md` - operations
8. `docs/glossary.md` - vocabulary

## Judge auth (the one manual step)

The judge shells out to the host's Claude Code CLI (`claude -p`, ADR-0015). Headlessly it
returns 401 until a token is minted: run `claude setup-token` once and save
`CLAUDE_CODE_OAUTH_TOKEN=<t>` in `~/.config/finforge/claude_oauth.env` (chmod 600).
`FINFORGE_FIXTURE_MODE=1` bypasses the judge entirely, so CI never shells out.

## Hard rules (do not violate)

- No new dependency without an ADR
- No PR without tests; mypy `--strict` clean; coverage `>= 85`
- No `print()` - use `structlog` via `finforge_core.logging.get_logger`
- No secrets in committed files (paper keys live in `~/.config/alpaca-mcp/alpaca.env`)
- Never un-pin the paper broker; the real-money path is seven-gated and human-only
- Never stage `scripts/go_live_after_audit.sh` (it must stay untracked)

## Common operations

```bash
# Add a provider
# 1. cp -r packages/providers/src/finforge_providers/finnhub <new>; adapt; capture fixtures
# 2. add a test file; register in registry.py
# 3. add to the "providers do not import each other" contract in pyproject.toml
# 4. one ADR if it introduces a new EdgeSource the generator can propose over

# Add a scorecard criterion
# 1. ADR if the rubric is new
# 2. packages/scorer/src/finforge_scorer/criterion_NN_<name>.py + >=4 tests
# 3. register in default_scorers in aggregate.py; link to migrated/scorecard.md

# Recover from a corrupted DB
# 1. restore the latest dated backup written by reconcile (data/backups/)
# 2. finforge doctor
```

## When something breaks

1. `finforge doctor` (deep health: DB integrity, cron freshness, broker, judge auth)
2. `git log -10 -- packages/<area>` (what changed recently)
3. `uv run pytest packages/<area>/tests -v` (focus tests)
4. Read the JSON logs; filter by `correlation_id`
