# 0030 — Fork from nimbus-trade: the dream-spec capability-test machine

- **Status:** Accepted
- **Date:** 2026-07-03
- **Decider(s):** joe (owner)

## Context

This repository's git history through this commit is identical to `joebrashear100/
nimbus-trade` — every ADR from 0001 through 0029, every migration, all 772 tests. That
history documents finforge's original path: a greenfield financial-advisor platform
(ADR-0001) that pivoted (ADR-0021 onward) into an autonomous edge-finding machine —
discover, place on paper, grade, meta-learn, evolve, control for multiple testing, and
surface a ranked shelf of confirmed structures with a seven-gated path to real money
(ADR-0029). That build reached feature-complete on `nimbus-trade`'s
`feature/autonomous-core` branch.

The owner then reframed the goal. Not "find a verified edge and don't fool yourself
safely," but: **build the highest-quality real-money agentic trading system possible,
grounded in the best data obtainable, as a test of whether this is possible in today's
age — profit or loss is explicitly irrelevant.** Assessed against that reframed goal,
finforge's spine — immutable grading, calibration, Bayesian self-tuning, BH-FDR
multiple-testing control — was judged rare, hard-won, and load-bearing: almost every
retail "AI trades and it works" project is self-delusion (look-ahead leakage,
survivorship bias, p-hacking), and this spine is architected specifically not to lie to
itself. It should be kept, unchanged. But the system was judged thinnest on exactly the
two axes the new goal weights heaviest: data depth and correctness, and agent cognitive
ceiling — with honest execution/market-impact modeling as a third gap.

## Decision

**Fork, rather than extend nimbus-trade in place.** The reason is identity coherence, not
architecture: nimbus-trade's docs already carried one pivot's worth of "here's what this
used to be" baggage (the advisor-platform origin vs. the autonomous-machine reality —
reconciled in nimbus-trade commit `8b2b4b9`, immediately before this fork). Layering a
second pivot's worth of reframing on top would repeat that same incoherence. A fork gives
this repository's docs one clean story, told from line one, instead of layered history.

The fork preserves full git history (`git clone`, not a fresh `git init`) specifically so
the 29 prior ADRs and every test remain available as working reference — nothing about
*why* the spine is built the way it is gets lost. `nimbus-trade` itself is not abandoned;
it remains a complete, working, paper-only, seven-gated reference implementation. It is
simply no longer the active development target — this repository is.

**What transfers unchanged:** every package (`core`, `store`, `scorer`, `rules`, `agents`,
`orchestration`, `backtest`, `regime`, `portfolio`, `behavior`, `tax`, `alerts`, `views`,
`cli`), all 772 tests, the three import-linter contracts, the `finforge_*` package and CLI
naming (renaming was considered and rejected — 392 references, zero functional benefit;
the repo/system name split already worked fine, since the actual incoherence was stale
docs, not the name itself).

**What's new**, each its own ADR as it lands: a point-in-time-correct data platform (the
single biggest lever — the thing that decides whether this capability test is real or
self-deception), a richer agent-cognition/compile-target layer beyond the binary catalyst
scorecard, expanded high-value data providers, and honest execution/market-impact
modeling. The guardrail across all of it: data breadth, agent freedom, and statistical
verification grow in lockstep, or the result is an overfit dressed up as an edge.

## Options considered

1. **Fork to a new repository (selected).** Clean identity break; full history preserved;
   nimbus-trade stays intact as a working reference. Cost: two repositories to be aware
   of, a naming decision.
2. **Extend nimbus-trade in place (rejected).** No repository-management overhead, but
   repeats the exact stale-identity problem just fixed in nimbus-trade's docs — a third
   layer of "here's what this used to be" on top of a repo that already had two.
3. **Fresh `git init`, hand-copy the spine (rejected).** Would lose the ADR trail's
   connection to its own history and the ability to `git log`/`git blame` back through why
   any part of the spine is built the way it is. Strictly worse than a history-preserving
   clone for no benefit.

## Consequences

- **Positive:** this repository's docs describe one coherent mission from the first
  commit; nimbus-trade remains untouched and usable; the hard-won spine (772 tests, three
  enforced import boundaries, the FDR-confirmed verification discipline) carries over
  with zero rebuild risk.
- **Negative:** two live repositories now exist with shared ancestry — a contributor
  needs to know which one is the frozen reference and which is active (this ADR and
  nimbus-trade's own docs both say so explicitly).
- **Neutral:** the working repo name (`sextant`) is a placeholder in the sense that it's
  trivially renamable (`gh repo rename`) and was not treated as a blocking decision.

## Follow-ups

- ADR-0031: point-in-time query API, the `observed_at` restatement discipline rule, and
  survivorship-safe universe tracking.
- ADRs 0032+: provider expansion batches (options surface, 13F, transcripts,
  microstructure), following the same fixture-first pattern as ADR-0027.
- An ADR for the first new compile-target route (options-positioning-gated), proving the
  Hypothesis/compiler/meta-learner pipeline generalizes beyond catalyst structures.
- An ADR for the execution/market-impact model.

## References

- `nimbus-trade` ADRs 0001-0029 (full prior history, identical through this fork point).
- nimbus-trade commit `8b2b4b9` (the doc reconciliation immediately preceding this fork).
- The approved build plan (six phases, A-F) covering this ADR's follow-ups in detail.
