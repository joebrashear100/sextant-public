# 0024 — Bridge the mechanical strategy lab into the typed store

- **Status:** Accepted
- **Date:** 2026-07-03
- **Decider(s):** tech-lead, portfolio-architect

## Context

The 4-year machine's binding constraint on reaching a *verified* edge is sample
rate: the binary catalyst track places 1-3 trades/month, so per-structure evidence
accrues slowly. Meanwhile `scripts/strategy_lab.py` already paper-trades several
high-frequency mechanical rules daily into a self-contained
`data/lab/ledger.jsonl` - many graded outcomes per week - but that ledger never
touches the typed store, so the structure meta-learner (ADR-0022) cannot see it.
Phase 2 wires it in to cut time-to-significance.

Constraints unchanged (mypy strict, ruff, import-linter, coverage >= 85, hermetic).
The hard design problem: fold mechanical outcomes into `order_outcomes` for
structure learning WITHOUT polluting the binary framework's probabilistic surfaces
(catalyst-type priors and the calibration/Brier report), and without the broker
reconciler ever touching these synthetic rows.

## Decision

`orchestration/lab_ingestion.py::ingest_lab_ledger` syncs closed ledger trades into
the store:

- **One mechanical hypothesis per lab strategy.** Each strategy becomes a persisted
  `hypotheses` row with a stable id `lab-<strategy>`, `route=mechanical_lab`, and
  features `mechanical` / `strategy:<name>` / `edge:technical_reversion`. Distinct
  ids per strategy (not the `Hypothesis` structural hash, which would collapse all
  mechanical strategies together) give the learner both a per-strategy edge and a
  pooled `mechanical` signal.
- **One terminal outcome per closed trade.** Each closed ledger row becomes a
  synthetic `order_outcomes` row (via `write_order` + `record_prediction` +
  `set_catalyst_resolution` + `set_outcome_status`), graded favorable/unfavorable by
  realized-PnL sign and linked to its strategy's hypothesis.
- **Clean separation from the binary surfaces:**
  - `predicted_p=None` and `catalyst_type=None`, so lab rows are excluded from the
    catalyst-type priors (`recalibrate_priors` filters non-null catalyst types) and
    from the calibration report - which this ADR also tightens to consider only
    `predicted_p`-bearing (binary) outcomes for its sample size and edge summary.
  - Rows are written `closed` + resolved (terminal), so the broker reconciler (which
    processes `awaiting_fill`/`open`, and `closed`+`pending` for grading) never
    re-touches them.
- **Idempotent.** Order ids derive from the ledger trade id and every writer is
  insert-or-replace, so re-ingesting the same ledger never double-counts.
- **Wiring.** `finforge ingest-lab` (default `data/lab/ledger.jsonl`), run in
  `scripts/reconcile_daily.sh` immediately BEFORE `finforge reconcile`, so the same
  post-close pass relearns structure edge from the freshly synced lab outcomes; a
  new `views/structure_edge.md` is regenerated alongside.

## Options considered

1. **Synthetic order_outcomes per closed lab trade, separated by null predicted_p /
   null catalyst_type / terminal status (selected).** Reuses the existing writers and
   the one learner; mechanical edge shows up in `view structure-edge` while the
   binary calibration stays pure.
2. **A separate `lab_trades` table + a second learner (rejected).** Duplicates the
   shrinkage math and the feature-attribution join for no benefit; the whole point
   is that mechanical and catalyst structures share ONE structure-edge learner.
3. **Use the `Hypothesis` model for lab strategies (rejected).** Its id hashes
   structural fields that don't include the strategy name, so every mechanical
   strategy would collapse to one id and one pooled posterior - losing per-strategy
   edge. Synthesizing the hypothesis row directly (primitive writer args) keeps them
   distinct.

## Consequences

- **Positive:** the structure learner now sees many outcomes per week, so mechanical
  structures reach the min-sample gate in weeks not years; per-strategy and pooled
  `mechanical` edge become visible; binary calibration is untouched (and slightly
  more correct - it now reports binary sample size, not binary+mechanical).
- **Negative:** lab outcomes are graded by raw PnL sign (a small win and a small loss
  count equally), a coarser signal than the binary catalyst resolution; the lab and
  the store remain two writers of different things (the lab owns the ledger; the
  store owns the graded copy) reconciled only at ingest time.
- **Neutral:** ingestion is opt-in via the cron line; the ledger stays the lab's
  source of truth and the store copy is fully re-derivable from it.

## References

- `orchestration/lab_ingestion.py`; CLI `ingest-lab`; `scripts/reconcile_daily.sh`.
- `backtest/calibration.py` (binary-only sample size + edge).
- `store/writers/{orders,outcomes,hypotheses}.py` (reused writers).
- ADR-0022 (structure meta-learner this feeds), ADR-0023 (the catalyst loop it
  parallels). Road-to-100% plan Phase 2.
