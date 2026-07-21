# 0025 — Scientific immune system: multiple-testing confirmation + regime/decay

- **Status:** Accepted
- **Date:** 2026-07-03
- **Decider(s):** tech-lead, portfolio-architect

## Context

The structure meta-learner (ADR-0022) publishes a Bayesian-shrunk edge per feature,
and Phase 2 (ADR-0024) feeds it many mechanical outcomes. But a learned posterior is
NOT a verified edge: the more structures the generator probes over a multi-year run,
the more will clear the min-sample gate by pure luck. This is the single biggest
danger in "set and forget for 4 years then find a verified edge" - without
multiple-testing control, the machine confidently reports data-mined noise. Phase 3
adds the discipline that makes "verified" trustworthy, and captures regime so edge
can be read in context and losers retired.

Constraints unchanged, plus a hard one: no new runtime dependency, so the statistics
must be stdlib only (no scipy/numpy).

## Decision

**Confirm edges with an exact-binomial test + Benjamini-Hochberg FDR control.**
`orchestration/hypothesis_validation.py`:

- `confirm_structures` tests each structure feature's favorable count `k` of `n`
  resolved outcomes against the no-edge null p0 = 0.5 with an EXACT one-sided
  binomial survival function `_binomial_sf` (stdlib `math.comb`). Only
  positive-direction features with `n >= MIN_SAMPLE` are tested. Benjamini-Hochberg
  then controls the false-discovery rate across the whole tested set at
  `FDR_ALPHA = 0.10`: a feature is CONFIRMED only if its p-value clears its BH rank
  threshold `(i/m)*alpha`. So "confirmed" means the edge is unlikely to be one of the
  luckiest of `m` structures tested - the difference between finding an edge and
  fooling yourself.
- `flag_decayed_structures` builds a retirement queue: any feature with
  `n >= MIN_SAMPLE` whose favorable rate is below the null is a proven loser the
  generator should stop proposing.
- Both are recomputed caches with **replace-all** semantics (migration `0007`:
  `structure_confirmations`, `structure_decay_flags`), so a feature no longer tested
  or one that recovers leaves no stale verdict.

**Capture regime at placement.** Migration `0007` adds `order_outcomes.regime_label`;
the autotrade cycle stamps `current_regime(store).label` (`finforge_regime`) on every
placement (best-effort - "unknown" when the FRED VIX/curve facts are absent). This
records the conditions each trade was made under so edge can later be read
conditioned on regime and regime-shift decay detected.

**Wiring.** `finforge reconcile` now runs `confirm_structures` and
`flag_decayed_structures` right after `recalibrate_structure_edge`, off the same
graded outcomes. New views `finforge view confirmed` (the verified shortlist) and
`finforge view decay` (the retirement queue).

## Why exact binomial + BH, not deflated Sharpe

Deflated Sharpe is the right instrument for a *return series* (the mechanical lab's
per-trade returns are a future candidate). But a structure's signal here is a
*win/lose count*, for which an exact binomial vs p0 = 0.5 is the correct, assumption-
free test, and BH is the standard FDR control over many such tests. Both are exact and
stdlib-only. Deflated Sharpe on the lab return series is a noted follow-up.

## Options considered

1. **Exact binomial + Benjamini-Hochberg FDR (selected).** Correct for win-rate
   structures, stdlib-only, controls the multiple-testing trap directly.
2. **Raw per-feature significance, no correction (rejected).** Exactly the failure
   mode this phase exists to prevent: test enough structures and some pass at raw
   alpha by chance.
3. **Bonferroni instead of BH (rejected).** Correct but far more conservative;
   BH controls the false-discovery rate (the quantity we care about - "what fraction
   of confirmed structures are fake") with much better power.
4. **Regime-conditioned learning now (deferred).** Stamping `regime_label` captures
   the data; learning a per-(feature, regime) posterior is a follow-up once enough
   regime-diverse outcomes exist.

## Consequences

- **Positive:** "verified edge" now means FDR-confirmed, not merely learned - the
  machine can be trusted to separate signal from noise over years; losers are retired
  automatically; regime is captured for later conditioning; no new dependency.
- **Negative:** decay is currently a simple below-null flag (not yet windowed
  regime-shift detection); regime is captured but not yet learned-on; confirmation
  needs real sample, so early on few or no structures confirm (correct and honest).
- **Neutral:** confirmations/decay are recomputed caches, re-derivable from
  `order_outcomes` each reconcile.

## References

- `orchestration/hypothesis_validation.py` (`confirm_structures`,
  `flag_decayed_structures`, `_binomial_sf`); `regime/tag.current_regime`.
- migration `0007_confirmations.sql`; `store/{writers,queries}/hypotheses.py`
  (replace_* / confirmed_features / decayed_features).
- `finforge_views/{confirmed,decay}.py`; CLI `reconcile` + `view confirmed|decay`;
  `autotrade.py` regime stamp; `order_prediction.py` / `outcomes.py` regime thread.
- ADR-0022 (the learner this validates), ADR-0024 (the sample source). Road-to-100%
  plan Phase 3.
