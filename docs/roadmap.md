# Roadmap

## Inherited (see ADR-0030 for the full history)

This repository was forked from `joebrashear100/nimbus-trade` with full git history —
every ADR from 0001 through 0029 describes how the inherited spine was built: a typed
evidence store, a 12-criterion scorecard, a headless LLM judge, self-tuned Bayesian
priors, a meta hypothesis generator (parameterized strategy space -> LLM proposer ->
compiler -> structure-edge meta-learner), and an autonomous discover -> place -> grade ->
meta-learn -> evolve loop with BH-FDR multiple-testing control and a seven-gated
real-money path. That history is not re-narrated here — read
[`docs/adr/0030-fork-from-nimbus-trade.md`](adr/0030-fork-from-nimbus-trade.md) for why
this repository exists, and the inherited ADRs for how each piece was built.

## Current state (inherited, unchanged at fork point)

| Capability | Status | ADR |
|---|---|---|
| Typed evidence store + 12-criterion scorecard spine | Done | 0001-0007 |
| Alpaca paper broker (hard-pinned) + autotrade loop + Monte-Carlo gate | Done | 0009, 0010 |
| Multi-track event discovery + automated discovery | Done | 0011, 0012 |
| Outcome grading + reconciliation | Done | 0013 |
| Local cron go-live (paper) | Done | 0014 |
| Headless `claude -p` judge backend | Done | 0015 |
| Live fundamentals + biotech calendar | Done | 0016 |
| Insider (Form 4) + index/quote providers | Done | 0018, 0020 |
| Self-tuned Bayesian priors | Done | 0021 |
| Meta hypothesis generator (Levels 1-3) | Done | 0022 |
| Closed execution loop + hypothesis attribution | Done | 0023 |
| Mechanical-lab -> store bridge | Done | 0024 |
| Multiple-testing (BH-FDR) + regime + decay | Done | 0025 |
| Evolutionary breeding | Done | 0026 |
| News + analyst-action providers | Done (2 of 5 originally planned) | 0027 |
| Survival hardening + `doctor` watchdog | Done | 0028 |
| Verified-edge shelf + seven-gated real-money promotion | Done | 0029 |

Health at fork point: 772 tests, coverage >= 85, mypy `--strict` clean, ruff /
import-linter / bandit clean.

## The build-out plan (dream spec, approved 2026-07-03)

Seven phases, sequenced highest-leverage first. Each independently valuable, independently
verifiable, one ADR per concern — same discipline as the inherited history.

| Phase | Goal | Status |
|---|---|---|
| **A** | Fork mechanics + identity reset (this doc, ADR-0030, fresh README/architecture/onboarding) | Done |
| **B** | Verify the inherited spine (772 tests, quality gates) transferred intact | Done |
| **C** | Point-in-time-correct data platform — `as_of` queries pushed to SQL, an `observed_at` restatement discipline rule, survivorship-safe universe tracking | Done (ADR-0031) |
| **D** | Bloomberg-terminal-grade provider expansion — options surface, 13F holdings, earnings transcripts, market microstructure | Done (ADR-0033; microstructure deferred to F) |
| **E** | Richer agent-cognition / compile-target layer beyond the binary catalyst scorecard, starting with an options-positioning-gated route | Done (ADR-0034) |
| **F** | Honest execution / market-impact modeling (slippage, capacity, adverse selection) | Pending |
| **G** | Factor/risk-premia sleeve — value/momentum/quality/size tilt, verified by a long-horizon Sharpe/t-stat walk-forward rather than per-trade FDR confirmation | Done (ADR-0036) |

**Why this order:** C is the single biggest lever and the thing that decides whether the
capability test is real or self-deception — no look-ahead, no survivorship bias, restated
data handled correctly. D and E are largely parallelizable once C lands (E is already
unblocked — the Hypothesis/compiler/meta-learner pipeline was confirmed generic enough to
extend without a rewrite). F depends on D's microstructure data to calibrate honestly
rather than guess. G only needs C/D's point-in-time-fair fundamentals coverage, so it was
built independently of F rather than waiting on it — its live multi-year backtest and its
first real paper deployment are named as explicit, deliberately deferred follow-ups in
ADR-0036, not silently run as part of landing the sleeve itself.

**The guardrail that governs every phase:** data breadth, agent freedom, and statistical
verification grow in lockstep. More data plus a freer agent without more out-of-sample
discipline just builds a prettier overfit — every phase that expands data or cognition
pairs with a verification upgrade in the same phase, not a later one.

## How this doc is updated

Update the build-out table's status column as phases land, and add rows if a phase splits
or a new one gets approved. Record slips and reversals honestly; never compress the
history silently.
