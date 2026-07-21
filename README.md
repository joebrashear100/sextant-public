# sextant

> **Public snapshot.** This is a sanitized export of a private working repository:
> fresh git history, with personal financial data files removed (the code that
> consumes them documents their schemas). Generated evidence, logs, and views were
> never tracked. Snapshot date: 2026-07-21.

A point-in-time-correct, agentic real-money trading system — built as a capability test.

Not a profit vehicle. The question this repository exists to answer is whether a
disciplined, honestly-measured, autonomous trading agent grounded in the best data
obtainable is possible to build today. Profit or loss is explicitly not the measure of
success; a robust, out-of-sample-verified edge on honestly-modeled data is. Real money,
if it ever trades, is the victory lap — not the experiment.

`sextant` is the system and the repository (GitHub `joebrashear100/sextant`, cloned at
`~/sextant`). Internally, packages are still `finforge_*` — inherited from where this
repo forked from (see [Lineage](#lineage)) — and that's fine; it was never actually
confusing on its own.

## What it is

sextant discovers candidate trade structures, places them on paper through risk gates,
grades every outcome, meta-learns which *structures* actually pay, evolves its own
strategy population, and controls for multiple testing so a "verified edge" is
trustworthy rather than data-mined. It surfaces a ranked shelf of confirmed structures,
with a deliberate, seven-gated human path to put real money behind one. The defining
property at every layer: every claim is measurable, every rule is enforceable in code,
every prediction is graded, and nothing is allowed to fool itself.

On top of that inherited spine, this repository is building the three things a genuine
capability test needs: a **point-in-time-correct data platform** (no look-ahead, no
survivorship bias, restated data handled correctly — the thing that decides whether any
of this is real or self-deception), a **richer agent-cognition layer** that reasons
across more than a binary catalyst scorecard, and **honest execution/market-impact
modeling** so a paper result means something before anyone thinks about real money.

**The guardrail that governs every addition:** data breadth, agent freedom, and
statistical verification grow in lockstep. More data plus a freer agent without more
out-of-sample discipline just builds a prettier overfit.

## Lineage

This repository was forked from `joebrashear100/nimbus-trade` with full git history
preserved — every ADR back to 0001, every test. `nimbus-trade` remains a complete,
working, paper-only reference implementation; it is not active development, this
repository is. See [`docs/adr/0030-fork-from-nimbus-trade.md`](docs/adr/0030-fork-from-nimbus-trade.md)
for the full rationale, and [`docs/roadmap.md`](docs/roadmap.md) for what's inherited vs.
new.

## Quick start

```bash
uv sync
uv run finforge --version

# One fixture-mode cycle end to end (no network, no API keys):
FINFORGE_FIXTURE_MODE=1 uv run finforge hypothesize --db /tmp/sx.db
FINFORGE_FIXTURE_MODE=1 uv run finforge autopilot   --db /tmp/sx.db
FINFORGE_FIXTURE_MODE=1 uv run finforge reconcile   --db /tmp/sx.db
uv run finforge view shelf --db /tmp/sx.db
```

## The daily loop

```
hypothesize   generate + evolve structured hypotheses (the strategy factory)
    -> autopilot    discover candidates, risk-gate, place on paper, attribute to a structure
    -> reconcile    grade outcomes, recalibrate priors + structure edge, FDR-confirm, flag decay, back up
```

Read results with `finforge view <kind>`: `structure-edge`, `confirmed`, `decay`,
`shelf`, plus the per-ticker spine (`analyze`, `trace`) and operational views.

## Repo layout

```
packages/
  core/            # Pydantic models, Protocols, shared types (bottom of the stack)
  store/           # SQLite + sqlite-vec evidence store; the point-in-time query layer lives here
  providers/       # External-data adapters, one independent sub-package each
  scorer/          # 12-point asymmetric scorecard criteria
  rules/           # Typed hard-rule predicates
  agents/          # LLM judge (claude -p) + hypothesis proposer
  orchestration/   # The autonomous machine: autopilot, autotrade, reconcile, hypothesize,
                   #   evolution, hypothesis validation (FDR), promotion, brokers (paper + gated live)
  regime/          # Macro-regime tagging
  backtest/        # Monte-Carlo go-live gate, EV calibration, execution/market-impact modeling
  portfolio/ behavior/ tax/ alerts/ views/ cli/

docs/
  adr/             # Architecture Decision Records — 0001-0029 inherited, 0030+ new
  roadmap.md       # What's inherited, current state, the build-out plan
  architecture.md  # System diagram + enforced dependency direction
  onboarding.md    # Taking over sextant cold
```

## Real money is deliberately hard

The paper broker is hard-pinned to `paper-api.alpaca.markets` and can never reach a live
endpoint. A separate, independently-gated module is the only place a live endpoint is
reachable, and it demands seven independent locks. Nothing in the autonomous loop calls
it. This is inherited unchanged from nimbus-trade — see
[`docs/adr/0029-shelf-and-gated-real-money.md`](docs/adr/0029-shelf-and-gated-real-money.md).

## Development

Quality bar on every change: mypy `--strict`, ruff + format, import-linter, bandit,
coverage `>= 85`, one ADR per architectural concern, small atomic commits.

## License

Proprietary. Not for redistribution.
