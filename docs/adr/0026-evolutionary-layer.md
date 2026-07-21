# 0026 — The evolutionary layer (breed winners, retire losers)

- **Status:** Accepted
- **Date:** 2026-07-03
- **Decider(s):** tech-lead, portfolio-architect

## Context

Level-3 meta-learning (ADR-0022) and the confirmation gate (ADR-0025) tell the
machine which structures pay; nothing yet ACTS on that to search harder around the
winners. The generator samples a fixed seed space and takes LLM proposals, but it
does not intensify the search near a proven structure. Phase 4 adds directed local
search: breed new hypotheses in the neighborhood of FDR-confirmed structures.

## Decision

`orchestration/evolution.py::evolve_population`:

- **Parents = confirmed base structures.** A persisted hypothesis is a breeding
  parent when any of its structure features is FDR-confirmed AND it is a *base*
  structure (`origin` seed/llm, not itself a mutation).
- **Children = single-axis mutations.** Each parent yields a small, deterministic
  neighborhood: toggle the structural-floor gate, the insider gate, the evidence
  gate, or shift the holding window. Children carry `origin=mutation`, a `parent_id`
  (the parent's persisted id), and `generation+1`, so lineage is traceable. Each is
  compiled and persisted; ones that fail to compile or collapse back onto the parent
  are dropped.
- **Retirement is implicit.** Decayed features already carry a low learned posterior,
  and `hypothesis_space.hypothesis_weight` samples toward high-posterior features, so
  losers are deprioritized without a separate cull. Evolution only does the breeding
  half.
- **Wiring.** `finforge hypothesize --evolve` (default on) runs `evolve_population`
  after generation, so the daily/weekly generation cadence both proposes new
  structures and breeds from confirmed ones.

## Why breed only base structures (one generation per pass)

If children that retain a confirmed feature became parents on the next pass, the
population would explode combinatorially and evolution would not be idempotent.
Restricting parents to base (non-mutation) structures makes each pass advance exactly
one generation from the base population, deterministically and idempotently. Deeper,
multi-generation lineages (promoting a validated mutation to a base structure) are a
deliberate follow-up gated on the mutation itself being confirmed.

## Options considered

1. **Deterministic single-axis mutation of confirmed base structures (selected).**
   Idempotent, traceable, focuses search where evidence says to, no RNG.
2. **Random/genetic crossover between structures (rejected for now).** More
   expressive but non-deterministic, harder to reason about and test, and premature
   before there is a population of confirmed structures to cross.
3. **An explicit cull of decayed structures (rejected).** Redundant - the sampler's
   edge-weighting already deprioritizes losers; a hard delete would lose the graded
   history that keeps the decay flag honest.

## Consequences

- **Positive:** the machine now intensifies its search around proven structures
  instead of only sampling a fixed space; lineage is recorded (`origin`/`parent_id`/
  `generation`); idempotent and deterministic so a scheduled run is safe.
- **Negative:** only one generation deep per pass, and only single-axis mutations
  (no crossover); a mutation is not itself promoted to a breedable base until a
  future generation-advancement step; mutations are only as good as the confirmation
  signal feeding them.
- **Neutral:** children are ordinary hypotheses in the same table, discovered/placed/
  graded by the same closed loop (ADR-0023) - evolution adds no new execution path.

## References

- `orchestration/evolution.py`; CLI `hypothesize --evolve`.
- reuses `hypothesis_compiler.compile_hypothesis`, `store` hypotheses writers/queries,
  `confirmed_features` (ADR-0025), `hypothesis_space.hypothesis_weight` (retirement).
- ADR-0022 (generator), ADR-0025 (confirmation that gates breeding). Road-to-100%
  plan Phase 4.
