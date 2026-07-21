# 0022 — Meta hypothesis generator (parameterized space, LLM proposer, structure meta-learning)

- **Status:** Accepted
- **Date:** 2026-07-03
- **Decider(s):** tech-lead, portfolio-architect

## Context

ADR-0021 lifted the framework's *instincts* from a frozen literature number to a
Bayesian prior learned per catalyst type. But the *strategy itself* was still
hand-written: one 12-point scorecard, applied to a fixed set of curated catalyst
tracks. The north-star goal — "set it and forget it for years, come back to a
strategy with a verified edge" — needs the machine to **invent, test, and select
among strategies**, not just tune one. A generator that probes the market broadly
is the missing half; the ADR-0013/0021 grading-and-calibration spine is what keeps
"verified" honest (it is the verifier that stops a broad scan from crowning noise).

The jump has three natural rungs, and this ADR builds all three:

- **Level 1** — stop hard-coding one strategy; define a *parameterized space* of
  strategies and let the machine enumerate/sample it.
- **Level 2** — let the LLM *propose* new strategies (the judge seam run in
  reverse), and *compile* each proposal to a runnable, route-tagged form.
- **Level 3** — meta-learn over strategy *structure*: learn which structural
  features pay (not just which catalyst types), and feed that back to bias what
  the generator proposes next.

Constraints (unchanged): no new runtime dependency (stdlib `random`/`json` +
the existing `claude -p` seam), mypy `--strict`, ruff, import-linter (core imports
nothing internal; store imports no scorer/agents/orchestration; agents and store
stay mutually ignorant), coverage >= 85%, CI hermetic (the proposer runs under
`FINFORGE_FIXTURE_MODE=1` against a canned batch, never shelling out).

## Decision

### The atom — `Hypothesis` (core)

A `Hypothesis` (`finforge_core.models.hypothesis`) is a frozen, structured strategy
spec: `edge_source` x `catalyst_types` x gates (`require_structural_floor`,
`require_insider_cluster`, `require_primary_evidence`) x holding window, plus
descriptive (`name`/`thesis`) and provenance (`origin`/`generation`/`parent_id`)
fields. Two derived properties make it the meta atom:

- **`hypothesis_id`** = sha256 over the **structural fields only** (16 hex).
  Excludes name/thesis and provenance, and sorts `catalyst_types`, so two
  proposals that rediscover the same structure collapse to one id — the dedupe key
  that keeps the population and the evidence pool from fragmenting.
- **`structure_features`** = the tag set the Level-3 learner scores
  (`floor_gated`, `insider_confirmed`, `edge:mispricing_connected`,
  `catalyst:merger_close`, `mechanical`, ...). A hypothesis's realized edge is
  credited to every feature it carries.

### Level 1 — the parameterized space (`orchestration/hypothesis_space.py`)

Axes (edge source x catalyst grouping x gate variant x holding window) whose
product is the strategy space. `enumerate_space()` is a deterministic, deduped
bounded walk (the seed population); `sample_space(seed, k, feature_weights)` is a
**weighted, without-replacement** draw whose determinism comes from an explicit
`random.Random(seed)` (never the global RNG or wall-clock, so runs reproduce and
tests pin draws). `hypothesis_weight` scores a candidate by the mean learned edge
of its features (neutral 0.5 when unlearned) — the seam where "what paid" steers
"what to try next".

### Level 2 — propose + compile

- **Proposer** (`agents/hypothesis_proposer.py`) runs the same `complete_typed`
  LLM seam as the judge, the other way: it returns a validated
  `HypothesisProposalBatch` (never prose), each proposal coerced to a canonical
  `Hypothesis` (`origin=llm`). Coercion is **fail-soft per proposal** (a bad enum
  or invalid spec drops just that one) and deduped by `hypothesis_id`. The learned
  per-feature edge is rendered into the prompt (exploit high-edge structures,
  still allowed to explore) — passed *in* as a dict so agents import no store.
- **Compiler** (`orchestration/hypothesis_compiler.py`) is a pure, total function
  `compile_hypothesis(h) -> CompiledStrategy`. It **validates executability**
  (gated ⇒ names ≥1 catalyst type; mechanical ⇒ no catalyst types and no
  structural-floor gate; hold window well-ordered), raising
  `HypothesisCompileError` otherwise, and **routes**: gated ⇒
  `catalyst_discovery` (the existing binary track), mechanical ⇒ `mechanical_lab`.
  It carries `structure_features` verbatim so a graded order can credit them back.

### Level 3 — structure meta-learning (`store` 0006 + `recalibration.py`)

- **Migration `0006_hypotheses.sql`** adds `hypotheses` (the population, with
  `structure_features` as a JSON array), a nullable `order_outcomes.hypothesis_id`
  link (backward compatible — pre-existing outcomes credit no feature), and a
  `learned_structure_edge` cache (one row per feature that cleared the gate).
- **Store layer** (`writers/hypotheses.py`, `queries/hypotheses.py`) — primitive
  only, import-clean. `resolved_outcomes_by_structure_feature` joins graded
  outcomes to their hypothesis and **expands features in Python** (not `json_each`)
  so it runs on any SQLite build, crediting each outcome to every feature it
  carried. `feature_edge_weights` is the hot-path read the generator consumes.
- **Learner** (`orchestration/recalibration.recalibrate_structure_edge`) reuses
  the exact ADR-0021 shrinkage `(prior_mean*K + k)/(K + n)` with the same
  `K = 20`, `MIN_SAMPLE = 5`, but shrinks toward a **neutral 0.5 anchor** —
  features are heterogeneous, so there is no per-feature literature number.
  Fail-soft per feature; idempotent.
- **Fully automatic** — `finforge reconcile` now calls both `recalibrate_priors`
  and `recalibrate_structure_edge` off the same `now`, right after grading, so the
  generator's next batch is biased by what just resolved. No new scheduling.
- **Surfaces** — `finforge hypothesize` (generate → compile → persist) and
  `finforge view hypotheses` / `finforge view structure-edge`.

## Key design choices (and why)

- **Structural identity, not name identity.** Crediting realized edge to a *shared
  structure* across rediscoveries is the whole lift over per-strategy learning:
  `floor_gated` pools evidence from every hypothesis that carries it, so it clears
  the min-sample gate far sooner than any single strategy would. That only works
  because `hypothesis_id` and the join are keyed on structure.
- **Neutral 0.5 anchor for features.** A per-feature literature prior does not
  exist; shrinking toward neutral keeps a low-`n` feature honest (2-for-2 is not
  edge) and lets it sharpen as outcomes accrue — the same discipline as the
  catalyst-type tuner, which is what makes a broad scan safe rather than a
  data-mining trap.
- **Compiler is pure and total.** No I/O, so it is trivially testable and safe in a
  tight loop; validation lives here (one door) rather than smeared across callers.

## Options considered

1. **Three explicit levels with structure-level meta-learning (selected).**
   Reuses the ADR-0013/0021 spine; the generator is additive and the existing
   discovery/grading path is untouched.
2. **Free-form LLM strategies as code/text (rejected).** Letting the model emit
   arbitrary rules maximizes creativity but is unexecutable, unauditable, and
   impossible to meta-learn over (no stable structure to credit). The structured
   `Hypothesis` + compiler is the trade: bounded expressiveness for a spec the
   whole loop can run and score.
3. **Per-strategy learning only (rejected).** Learning P per whole strategy is the
   obvious move but starves: at 1-3 trades/month each strategy accrues outcomes
   far too slowly to ever clear a gate. Structure features pool evidence, which is
   the only way this converges in a useful time.
4. **`json_each` for feature aggregation (rejected).** Cleaner SQL, but JSON1 is
   not guaranteed on every SQLite build; Python-side expansion is portable and the
   volumes are tiny.

## Consequences

- **Positive:** the machine now invents, compiles, persists, and (once trades
  grade) meta-learns over its own strategies; generation is biased by realized
  structure edge; every new surface is import-clean and hermetic; the binary
  discovery track and the grading spine are unchanged.
- **Negative:** the loop is not yet *closed at execution* — placing a compiled
  hypothesis's trades and stamping `order_outcomes.hypothesis_id` at placement is
  a follow-up (the link writer and schema exist and are tested; the autotrade wiring
  is deferred). Multiple-testing / deflated-Sharpe control across many structures
  is not yet implemented and is the key guard before trusting a "verified edge".
  Two tunables (`K`, `MIN_SAMPLE`) remain hand-set (inherited from ADR-0021).
- **Neutral:** `learned_structure_edge` and `hypotheses` are caches/populations
  re-derivable from `order_outcomes`; the generator is opt-in via `finforge
  hypothesize` and never auto-arms trading.

## Follow-ups

- Close the execution loop: place from compiled hypotheses and set
  `order_outcomes.hypothesis_id` at placement time (autotrade wiring).
- Add multiple-testing control (deflated Sharpe / FDR budget) before promoting a
  structure to capital — the guard that makes a multi-year scan's "verified edge"
  trustworthy rather than data-mined.
- An evolutionary layer: mutate high-edge structures (`origin=mutation`,
  `parent_id`) and retire persistent losers.

## References

- `packages/core/src/finforge_core/models/hypothesis.py`, `enums.py`
  (`EdgeSource`, `HypothesisOrigin`).
- `orchestration/hypothesis_space.py`, `hypothesis_compiler.py`,
  `hypothesis_pipeline.py`, `recalibration.recalibrate_structure_edge`.
- `agents/hypothesis_proposer.py`, `prompts/hypothesis_proposer_v1.md`.
- `store/migrations/0006_hypotheses.sql`, `writers/hypotheses.py`,
  `queries/hypotheses.py`.
- `finforge_views/hypotheses.py`, `structure_edge.py`; CLI `hypothesize` +
  `view hypotheses` / `view structure-edge`.
- ADR-0013 (grading spine), ADR-0021 (self-tuned priors — the parameter-level
  learner this generalizes), ADR-0015 (`claude -p` judge seam the proposer reuses).
