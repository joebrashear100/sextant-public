# 0034 — Options-positioning-gated route: the first proof of the meta-generator's extensibility claim

- **Status:** Accepted
- **Date:** 2026-07-04
- **Decider(s):** joe (owner)

## Context

ADR-0030's Phase E scope made a specific, checkable claim: the meta-generator's L1-L3
layers (the `Hypothesis` model, the LLM proposer, compiler validation, the structure-edge
meta-learner, BH-FDR confirmation) are already generic and route-agnostic, and the
catalyst-specificity lives in exactly two places (`autotrade.py`'s placement loop and
`evolution.py`'s breeding filter). The plan named this a claim to be proven, not assumed:
"take it all the way through discovery → placement → learning → FDR confirmation as proof
the extensibility verdict holds in practice, before opening the framework to more
families." Options-positioning was chosen as the first family — a clean gate vocabulary,
real data freshly landed in Phase D (`OptionsChain`, and `tradier`'s existing
`iv_percentile`), and well-documented literature on informed options flow leading equity
moves.

Re-reading the actual code before building confirmed the claim was accurate but
incomplete in one place the plan's own research had not reached: `hypothesis_compiler.py`,
`hypothesis_runtime.py`, `evolution.py`, and `hypothesis_space.py` are exactly as generic
as described. But the plan's research had not traced as far as
`finforge_agents.hypothesis_proposer`'s own wire schema (`HypothesisProposal`) — a
deliberately separate, minimal Pydantic model the LLM's structured output is coerced
through before becoming a canonical `Hypothesis`. That schema did not carry the new gate
fields, which would have made the new route compile-time reachable but practically dead
from the one live path (`finforge hypothesize`) that actually produces hypotheses —
`hypothesis_space.py`'s `enumerate_space`/`sample_space` (Level 1) turned out to be called
by nothing in production, exercised only by their own unit tests, a pre-existing fact this
investigation surfaced rather than something this ADR changes.

## Decision

### The additive extension, exactly as scoped

- **`EdgeSource.OPTIONS_POSITIONING`** — new enum value.
- **Two new `Hypothesis` gates**: `require_iv_rank_extreme`, `require_unusual_options_volume`,
  wired into the structural identity key and into `structure_features` as
  `iv_rank_gated`/`unusual_volume_gated` tags, mirroring the existing three catalyst gates
  exactly.
- **New `CompileRoute = "options_positioning"`**, chosen in `compile_hypothesis` when
  `edge_source == OPTIONS_POSITIONING`, checked *before* the existing catalyst/mechanical
  branch. Two new validation rules, symmetric with the existing ones: an
  options-positioning hypothesis must not be catalyst-gated, and the two new gates must
  not be set on any other edge source.
- **New runtime loader** `active_options_positioning_hypotheses`, parallel to
  `active_catalyst_hypotheses`.
- **New discovery/placement surface**, `finforge_orchestration.options_positioning` — the
  genuinely new module; see below.
- **Evolution generalized via a parallel breeding path**, not a rewrite: a second
  `(reconstruct, mutate)` pair (`_reconstruct_options_parent`/`_options_mutations`)
  alongside the existing catalyst one, tried in order per row in `evolve_population`.
  `mechanical_lab` remains deliberately unbred (unchanged reasoning: its "structure" is an
  external rule, not a gate set).
- **The live proposer wire schema fixed to actually carry the new gates** —
  `HypothesisProposal` gained the two fields, `_to_hypothesis` passes them through, the
  system prompt and rendered user message document the new validation rule, and the
  fixture batch (`hypothesis_proposer_MARKET.json`) gained a fifth, options-positioning
  example so `FINFORGE_FIXTURE_MODE=1` actually exercises the route end-to-end. Without
  this, the route would have compiled cleanly but never been reachable from
  `finforge hypothesize` in practice — caught by tracing the real call path
  (`generate_hypotheses` → `HypothesisProposer.propose`) rather than assuming
  `hypothesis_space.py`'s existence meant seeding was solved.
- **`hypothesis_space.py` also extended** (new options-positioning seed axes in
  `enumerate_space`) for its own internal consistency with its stated Level-1 purpose,
  even though — see Follow-ups — it is not the live seeding path today.

### The new discovery/placement surface: honest, narrower scope than the catalyst path

`options_positioning.py`'s `run_options_positioning_cycle` discovers by computing two
signals per ticker from real, point-in-time-fair facts — the latest `iv_percentile`
`FundamentalMetric` and an aggregate volume/open-interest ratio from the single most
recent `OptionsChain` snapshot (`facts_as_of`, kind-filtered) — and matches against active
structures' gates, same most-specific-wins rule as `autotrade._match_hypothesis`. Four
deliberate scope lines, each named explicitly rather than left as a silent gap:

1. **Trades the equity, not the options contracts.** Zero new execution-risk surface
   (margin, assignment, multi-leg). Reuses `OrderIntent`, the broker, and the $2,000 cap
   completely unchanged.
2. **Fixed-notional sizing** ($1,000, clamped to the same caps), since no 12-point rubric
   exists for this route and inventing one from nothing would be worse than an honest flat
   size. `OrderIntent.rubric_points`/`deploy_band` carry documented placeholders (`0`
   / `"half"`), not a fabricated score.
3. **Shares the catalyst book's kill switch, Monte-Carlo gate, and concurrency rail**
   rather than computing a bespoke risk model — this is the first run that will ever
   generate options-positioning outcomes, so no calibration data for a dedicated gate
   could honestly exist yet. Reusing the real, conservative existing gate was judged safer
   than fabricating a parallel one with invented parameters.
4. **No bespoke exit logic** — like every route in this system, deciding when to exit is
   already a human checkpoint; `reconcile.py` only ever detects an exit that already
   happened at the broker, never initiates one.

`autopilot.py`'s daily driver runs this cycle as a fifth step, after the existing catalyst
placement, against the same broker instance.

### The reconcile.py generalization this route's grading actually depends on

`options_positioning` trades carry no `catalyst_expected_date` (there is no event to key
off). `reconcile.py`'s `_grade` previously returned `"inconclusive"` unconditionally
whenever that field was absent — dead logic until now, since every prior live-placement
route was catalyst-gated. Generalized (factored the P&L-threshold check into
`_grade_by_pnl`, called directly when there is no catalyst date, before the catalyst-date
branch) so a non-catalyst outcome grades on realized P&L sign at exit instead of being
permanently stuck. The catalyst-gated branch's behavior is byte-for-byte unchanged — this
was verified by keeping every existing `test_reconcile.py` assertion passing unmodified
and adding two new tests for the previously-unreachable branch.

### A real bug this route's own build caught before shipping

The end-to-end proof — real `finforge hypothesize` output, fed real `TradierProvider`
fixture data, run through a real `run_options_positioning_cycle` against a fake broker —
surfaced a genuine scale bug before any unit test could: `IV_RANK_EXTREME_THRESHOLD` was
written as `80.0` on an assumed 0-100 scale, but `MNKD_options_summary.json`'s real
`iv_percentile` (`0.78`) is a 0-1 fraction, the scale `tradier`'s client has emitted since
before this phase. Every unit test I had written used equally-wrong-scale synthetic data
(`iv_percentile=87.0`), so they were internally self-consistent and green while the gate
would have been effectively dead code against any real fixture. Caught by running the real
CLI against real provider output — not by reasoning about the code in isolation — and
fixed by correcting the constant to `0.80` and every test fixture value to the same scale.
This is the exact "test the golden path against real data, not just internally-consistent
mocks" discipline the session has applied throughout.

## Options considered

1. **Trade the options contracts directly (rejected).** Would require an entirely new
   execution-risk model (margin, assignment, expiration) the seven-gate real-money system
   was never built around. The signal source and the traded instrument do not have to be
   the same thing; trading the equity keeps the blast radius at zero new risk surface.
2. **A bespoke Monte-Carlo-style risk gate for this route (rejected, deferred).**
   Considered and rejected for the same reason ADR-0031 deferred fixing `finance_toolkit`/
   `fred` inline rather than rushing it: no real calibration data exists yet for this
   specific trade type, and fabricating a rigorous-looking gate from invented parameters
   is a worse false-positive-avoidance failure than honestly reusing the existing gate.
3. **Force `hypothesis_space.py` to become the live seeding path, deleting or rerouting
   the LLM proposer (rejected, out of scope).** `hypothesis_space.py` being disconnected
   from `finforge hypothesize` predates this ADR; reconciling that architecture is a
   separate, larger decision than what a single new route needs to prove the
   extensibility claim. Flagged in Follow-ups instead of taken on unprompted.
4. **Generalize `evolution.py`'s single `_reconstruct_parent`/`_mutations` pair to cover
   both routes via a shared, dict-keyed gate representation (rejected).** Would require
   both routes' very different gate vocabularies (three catalyst gates plus catalyst
   types vs. two options-positioning gates) to be shoehorned into one generic shape.
   A parallel `(reconstruct, mutate)` pair per route — explicitly the plan's own named
   alternative — keeps each route's mutation semantics simple and type-safe.

## Consequences

- **Positive:** the extensibility claim is now proven in practice, not just argued from
  reading the code — a real hypothesis compiles, persists, reconstructs at runtime,
  discovers against real point-in-time-fair facts, would place a real (paper, dry-run
  capable) order, and — once outcomes accrue — grades and feeds the completely unchanged
  Level-3 learner and BH-FDR confirmation. Two real bugs (the stale wire schema, the IV
  scale) were caught by this build rather than shipped silently.
- **Negative:** the options-positioning risk gate is intentionally the same one the
  catalyst book uses, which is a real, named simplification — a large catalyst-book loss
  could block healthy options-positioning trading and vice versa, until enough
  options-positioning-specific data exists to justify a dedicated model.
- **Neutral:** `hypothesis_space.py`'s Level-1 seed functions remain disconnected from
  `finforge hypothesize`'s live path, now for both routes rather than one — an existing
  architectural fact this ADR did not introduce and chose not to unilaterally resolve.

## Follow-ups

- Once real options-positioning outcomes accrue (this route's own first runs), revisit
  whether a dedicated risk gate is justified instead of sharing the catalyst book's.
- Reconcile `hypothesis_space.py`'s orphaned status relative to the live
  `HypothesisProposer` path — either wire it in as a deterministic fallback/seed source
  when no learned edge exists yet, or document plainly that it is a reference
  implementation only, in its own small ADR.
- Phase F's execution-realism work is the natural home for ever trading the options
  contracts themselves, if that is ever justified — this ADR deliberately does not do so.

## References

- `packages/orchestration/src/finforge_orchestration/options_positioning.py`
- `packages/core/src/finforge_core/models/hypothesis.py`,
  `packages/orchestration/src/finforge_orchestration/hypothesis_compiler.py`,
  `hypothesis_runtime.py`, `evolution.py`, `hypothesis_space.py`
- `packages/agents/src/finforge_agents/hypothesis_proposer.py` (the live wire-schema fix)
- `packages/orchestration/src/finforge_orchestration/reconcile.py` (`_grade` generalization)
- ADR-0030 (names Phase E's scope and the options-positioning proof-of-concept choice)
