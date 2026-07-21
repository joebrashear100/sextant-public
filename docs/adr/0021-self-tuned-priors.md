# 0021 — Self-tuned probability priors (Bayesian shrinkage, auto-recalibrated)

- **Status:** Accepted
- **Date:** 2026-07-02
- **Decider(s):** tech-lead, portfolio-architect

## Context

ADR-0013 closed the *measurement* half of the learning loop: the framework now
grades its own placed orders (`order_outcomes.catalyst_resolution` in
{favorable, unfavorable, inconclusive}). But the *instincts* half stayed static.
The scorecard's base `P(favorable)` came only from cited-but-unvalidated
literature CSVs (`fda_base_rates.csv`, `merger_base_rates.csv`, ...) via each
track's `prior_loader`. Those priors never move: a merger track that has won 9 of
its last 12 resolved deals still opens every new candidate at the same literature
number. The framework could see it was right or wrong, but nothing fed that back
into what it believed going in.

Constraints (unchanged from the rest of the repo): no new runtime dependency,
mypy `--strict`, ruff, import-linter (the store may not import scorer/
orchestration), coverage >= 85%, CI hermetic. And a hard correctness constraint
unique to this change: the string a graded outcome persists for its catalyst type
must be **byte-identical** to the string the scorer later looks the learned prior
up under, or the loop silently never connects.

## Decision

Learn a prior per catalyst type from graded outcomes, and recompute it
automatically on every `finforge reconcile`.

Per catalyst type, with `n` resolved outcomes (favorable + unfavorable) of which
`k` were favorable:

    posterior_p = (prior_mean * K + k) / (K + n)

- `K = PSEUDO_STRENGTH = 20.0` — a pseudo-count that keeps the estimate pinned
  near the anchor until real evidence accrues.
- `prior_mean` — a curated shrink-toward anchor per catalyst type
  (`_PRIOR_MEAN`; e.g. `merger_close`/`tender_offer` ~0.85, `pdufa` ~0.55,
  `index_inclusion` ~0.90, default 0.5).
- Publish/use a learned prior only once `n >= MIN_SAMPLE = 5`.

Pieces:

- **Migration `0005_learned_priors.sql`** — a `learned_priors` cache table (one
  row per catalyst type). It is a *recomputed cache, not a ledger*:
  `order_outcomes` stays the source of truth and each reconcile re-derives the
  cache from scratch.
- **Store layer** (`writers/learned_priors.py`, `queries/learned_priors.py`) —
  primitive-only, import-clean. `resolved_outcomes_by_catalyst_type` aggregates
  graded outcomes into `(catalyst_type, n, k)`; `learned_prior_for` is the
  hot-path read; `upsert_learned_prior` is idempotent on `catalyst_type`.
- **Tuner** (`orchestration/recalibration.py`) — `recalibrate_priors` does the
  shrinkage, gates on `MIN_SAMPLE`, upserts, and returns a frozen
  `RecalibrationReport` (published + skipped-below-sample + errors). Fail-soft
  per catalyst type; idempotent; logs a `priors_recalibrated` summary.
- **Scoring feedback** (`discovery_v2._derive_from_facts`) — the initial
  `p_favorable` now prefers the learned prior:
  `learned -> literature prior -> 0.50`. The overlay/judge merge that follows is
  **unchanged**, so the judge can still override P per situation.
- **Fully automatic** — the CLI `reconcile` command calls `recalibrate_priors`
  right after `run_reconciliation`, off the same `now`. `reconcile_daily.sh`
  already runs `finforge reconcile` post-close, so no new scheduling.
- **Visibility** — `finforge view priors`.

## Key consistency (the write string == the read string)

The learned prior is keyed on the **`CatalystType` StrEnum `.value`** lowercase
string (e.g. `"merger_close"`), and both sides funnel through that value:

- **Write:** a `Catalyst` fact serializes via `model_dump(mode="json")`, which
  emits the StrEnum's `.value`. That flows `facts.payload_json` ->
  `_binary_universe` (`str(payload["catalyst_type"])`, a no-op on an already-str
  value) -> `BinaryCatalyst.catalyst_type` -> `order_prediction.record_prediction`
  -> `order_outcomes.catalyst_type` -> the tuner copies it verbatim into
  `learned_priors.catalyst_type`.
- **Read:** `derivation.nearest_binary_catalyst_type` returns
  `str(catalyst.catalyst_type)`; for a StrEnum, `str(member)` is the `.value`,
  and the explicit `str(...)` is required so SQLite binds the string, not the
  enum object.

`_PRIOR_MEAN` is therefore keyed on the real enum values (`merger_close`, not
`merger`). A round-trip test asserts a persisted outcome's `catalyst_type`
resolves to a derivation-lookup hit.

## Options considered

1. **Bayesian shrinkage with a min-sample gate (selected).** Honest at low `n`
   (3-for-3 does not become P=1.0), self-sharpens toward the empirical rate as
   outcomes accrue, and needs only the anchors we already curate. Cost: two
   tunables (`K`, `MIN_SAMPLE`) and the anchor table.
2. **Raw win-rate `k/n` (rejected).** This is exactly the failure mode the design
   exists to prevent: with a handful of resolved trades, `k/n` overfits to a few
   lucky or unlucky resolutions and swings the base P violently. Rejected on
   purpose — the shrinkage and the gate are the point.
3. **Finer `(catalyst_type, phase, indication)` cells (rejected for now).**
   Better in the limit, but `order_outcomes` stores `catalyst_type` (not phase/
   indication), and those cells would starve: at the framework's 1-3 trades/month
   cadence a per-type prior already accrues slowly; splitting further would leave
   nearly every cell below `MIN_SAMPLE` indefinitely. Catalyst-type granularity
   is the coarsest cell that both exists in the data and fills in a useful time.
4. **Let the LLM judge carry all adaptation (rejected as the mechanism).** The
   judge already overrides P per situation, but it has no memory of aggregate
   outcomes across trades — it cannot notice "this track has quietly been a
   90% winner." The learned prior is that memory; the judge still overrides on
   top.

## Consequences

- **Positive:** the base P adapts to the framework's own track record per
  catalyst type, automatically, with no new scheduling; a better starting point
  than a frozen literature number; the judge override is preserved; the store
  layer stays import-clean.
- **Negative:** two hand-set tunables (`K = 20`, `MIN_SAMPLE = 5`) not themselves
  learned; anchors are curated. At very low volume most types sit below the gate
  and fall back to the literature prior (by design). `posterior_p` is a base P,
  never a thesis — it does not touch the Stage-3 disqualifiers or the floor.
- **Neutral:** `learned_priors` is a cache; dropping it costs only one reconcile
  to rebuild. The tuner runs every reconcile even when nothing crosses the gate
  (cheap: one grouped query + a bounded loop).

## Follow-ups

- Revisit `(catalyst_type, posture)` cells once per-type volume clears the gate
  comfortably.
- Consider learning `K` / `MIN_SAMPLE` (or a per-type `K`) once there is enough
  history to evaluate calibration sensitivity to them.

## References

- `packages/store/src/finforge_store/migrations/0005_learned_priors.sql`,
  `writers/learned_priors.py`, `queries/learned_priors.py`.
- `orchestration/recalibration.py`,
  `orchestration/derivation.nearest_binary_catalyst_type`,
  `orchestration/discovery_v2._derive_from_facts`.
- `finforge_views/priors.py`; CLI `reconcile` + `view priors`.
- ADR-0013 (outcome grading & reconciliation — the measurement half),
  ADR-0011 (multi-track discovery), ADR-0016 (live fundamentals). FF-0072.
