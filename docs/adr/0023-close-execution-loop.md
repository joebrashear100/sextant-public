# 0023 — Close the meta execution loop (attribute placements to structures)

- **Status:** Accepted
- **Date:** 2026-07-03
- **Decider(s):** tech-lead, portfolio-architect

## Context

ADR-0022 shipped the meta generator (invent -> compile -> persist -> meta-learn),
but the loop was open at execution: `finforge hypothesize` created structures and
`recalibrate_structure_edge` could learn from them, yet nothing *placed trades from*
a structure or stamped `order_outcomes.hypothesis_id`. So the structure meta-learner
only moved if outcomes were linked by hand. Phase 1 of the road-to-100% plan closes
that gap so a scheduled cron makes the machine learn with zero human input.

Constraints unchanged: mypy `--strict`, ruff, import-linter (store imports no
scorer/orchestration), bandit, coverage >= 85, CI hermetic. Plus one hard
integrity rule surfaced during the build: `order_outcomes.hypothesis_id` carries a
FOREIGN KEY to `hypotheses`, so only an id that already exists may be stamped.

## Decision

**Attribute at placement, per candidate, to the most specific active structure.**
Rather than run a separate cycle per hypothesis (which would collide on the
date-keyed `order_id`/`run_id`), the single autotrade cycle discovers as before and
stamps each placed order with the `hypothesis_id` of the structure it instantiates.

Pieces:

- **`hypothesis_id` threaded to the store.** `record_prediction`
  (`store/writers/outcomes.py`) and `record_order_prediction`
  (`orchestration/order_prediction.py`) gain an optional `hypothesis_id`, written
  into the `order_outcomes` INSERT (column added by migration `0006`).
- **Per-candidate attribution** (`orchestration/autotrade.py`). `run_autotrade_cycle`
  gains `active_hypotheses: list[CompiledStrategy] | None`. Discovery is narrowed to
  the union of their tracks (efficiency); for each placed candidate,
  `_match_hypothesis` returns the id of the active structure that (a) targets the
  candidate's exact catalyst type and (b) has all its structural gates satisfied
  (`_gates_satisfied` reads the scorer-derived `structural_floor_pct` /
  `has_alignment_signal` / `has_primary_evidence`). Among matches, the one with the
  **most structure features wins**, so the graded outcome credits back the richest
  structure (floor-gated merger arb over bare merger arb). A candidate that matches
  nothing is still placed but carries no `hypothesis_id` (it teaches catalyst-type
  priors, not structure edge).
- **The active population** (`orchestration/hypothesis_runtime.py`).
  `active_catalyst_hypotheses` reconstructs a placement-ready `CompiledStrategy` from
  each persisted catalyst-routed `hypotheses` row: catalyst types from the
  `catalyst:<type>` feature tags, gates from `floor_gated`/`insider_confirmed`/
  `evidence_gated`. `min_adv_usd` and the holding window are not used at placement
  (sizing uses the scorer's fixed caps; exits are catalyst-date driven), so they are
  filled with harmless placeholders.
- **Autopilot wiring** (`orchestration/autopilot.py`). The placing cycle now passes
  `active_hypotheses=active_catalyst_hypotheses(store)`. Generation stays the
  separate `finforge hypothesize` cron - placement and generation are decoupled,
  each with a single responsibility. Every rail ($2k cap, <=2 concurrent, MC gate,
  kill switch, paper-only) is unchanged.

## Why most-specific-wins, and why post-hoc attribution

The structure learner credits an outcome to *every feature* of its single linked
hypothesis. Linking to the most-featured matching structure therefore maximizes the
features that get credited from one trade - the richest signal. Post-hoc
attribution (discover normally, then label) rather than one-cycle-per-structure
avoids id collisions and double-placement while still giving the learner exactly
what it needs: each catalyst trade credited to the structure it is an instance of.

## Options considered

1. **Per-candidate attribution in one cycle (selected).** No id collisions, no
   double-placement, richest feature credit, minimal change to the proven cycle.
2. **One constrained cycle per active hypothesis (rejected).** Cleaner conceptually
   ("go test structure X") but collides on the date-keyed `order_id`/`run_id` and
   would need every id parameterized; higher blast radius for no learning benefit.
3. **Drop the FK on `order_outcomes.hypothesis_id` (rejected).** Would let a stamp
   reference a vanished structure; the FK is cheap integrity and always holds in the
   real loop (the active population is read from the same table).

## Consequences

- **Positive:** running the daily cron now closes generate -> place -> grade ->
  learn with no human step; structure edge moves from real placements; unattributed
  catalyst trades still teach priors; all existing rails intact.
- **Negative:** attribution is only as good as the generated population - a catalyst
  trade with no matching structure is unattributed (by design). `CompiledStrategy`
  reconstructed for placement carries placeholder `min_adv_usd`/hold window (unused
  there); if a future caller needs the true values it must read the full hypothesis.
- **Neutral:** discovery is narrowed to the active population's tracks when any exist,
  which focuses compute; with no population it screens everything as before.

## References

- `orchestration/autotrade.py` (`run_autotrade_cycle`, `_match_hypothesis`,
  `_gates_satisfied`, `_active_tracks`), `orchestration/hypothesis_runtime.py`,
  `orchestration/order_prediction.py`, `orchestration/autopilot.py`.
- `store/writers/outcomes.py` (`record_prediction` + `hypothesis_id`),
  migration `0006_hypotheses.sql` (the FK + column).
- ADR-0022 (the generator this closes the loop for), ADR-0013 (grading spine),
  ADR-0021 (self-tuned priors). Road-to-100% plan Phase 1.
