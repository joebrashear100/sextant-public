# 0007 — v2.0 Asymmetric Scorecard implemented as an additive engine; legacy 12-criterion stubs slated for deprecation

- **Status:** Accepted (revisit when MVP graph migrates to v2.0)
- **Date:** 2026-06-30
- **Decider(s):** tech-lead, portfolio-architect

## Context

The repo shipped a 12-criterion scorecard as `packages/scorer/criterion_NN_*.py`. In practice those scorers are **stubs**: two return constants (`diversification_fit` → 0.5, `not_chasing` → 1.0), four are self-described placeholders for LLM-judged criteria, and `aggregate.py` takes an **unweighted mean** that discards each criterion's `confidence`. There are no disqualifiers and no operational pre-filters. The observable symptom: the `discover` screen rated essentially every catalyst name ≥7/12 — the bar was meaningless.

The **real** rubric — the declared single source of truth — lived only in the source framework repo (`joebrashear100/copilotfin:investments/scorecard.md`, v2.0) and had never been imported. It is a points-weighted system (criterion 1 worth 0–3, criteria 2–10 worth 1 each → max 12) with **Stage-3 disqualifiers** and **Stage-4 operational filters** that the code did not implement at all.

## Decision

**Implement v2.0 as a new, pure, additive engine** — `packages/scorer/asymmetric.py` (`score_asymmetric(inputs) -> AsymmetricScorecard`) — encoding the point math, Stage-4 filters, Stage-3 disqualifiers, deploy bands, and sizing table. Wire it into discovery behind an opt-in `finforge discover --rubric v2`. Import the canonical doc into `docs/migrated/scorecard.md` as a **mirror** of the copilotfin source-of-truth.

**Leave the legacy `criterion_NN_*.py` scorers and `aggregate.py` untouched** for now. They are load-bearing: the MVP orchestration graph, `Recommendation`, `ScorecardRun` persistence, `trace`, and the scorecard views all consume them, and the `CriterionScore`/`ScorecardRun` core models encode their 0–1 shape. Replacing them in place is a large blast radius (core models + store schema + MVP graph + ~50 tests).

## Options considered

1. **Additive new engine (selected).** v2.0 ships as its own module + discovery path; legacy untouched. Low risk, fully tested, makes the screen honest immediately.
2. **Rewrite the legacy scorers in place.** Correct end state, but mutates core models (`CriterionScore` 1–12 / 0–1, `ScorecardRun.aggregate_score`), the store schema, the MVP graph, and breaks dozens of tests in one change.
3. **Defer until the MVP graph is ready to migrate.** Leaves `discover` reporting a meaningless 7/12 in the meantime.

## Consequences

- Positive:
  - The real rubric is now executable and deterministic (pure function, replays identically), with 22 unit tests anchored to the doc's worked examples (perfect 12/12; VERA-style 8/12 killed by the no-floor disqualifier).
  - `discover --rubric v2` is honest: on the seeded universe every name the stub passed at 7–9/12 comes back **0 deployable** (ADV filter + no-floor DQ), matching the framework's "most don't qualify".
- Negative:
  - **Two scoring systems coexist** until the MVP graph migrates (FF-0141). The legacy stubs remain the default; v2.0 is opt-in.
  - `docs/migrated/scorecard.md` is a **copy** of the copilotfin source — the two can drift. The header notes the provenance; a future sync mechanism (or single-source import) is the fix.
- Neutral:
  - v2.0 takes typed inputs. Mechanical fields derive from facts/connectors; qualitative fields default to *not earned* and are supplied via an analyst `--judgments` overlay (see `docs/connector-criteria-coverage.md`).

## Follow-ups

- **FF-0141** — Migrate the MVP graph + `Recommendation` to v2.0; deprecate the stub scorers; make the aggregator confidence-weighted.
- **FF-0142** — Connector-driven derivation for the remaining v2.0 criteria.
- **FF-0143** — Compute the Kelly fraction (criterion 10) from P + upside-to-target + downside-to-floor.
- **FF-0144** — Seed a broader real catalyst universe for discovery.
- **FF-0145** — Reconcile `copilotfin:investments/binary-criteria.md` to defer to `scorecard.md`, and define how `docs/migrated/scorecard.md` stays in sync with the source.
