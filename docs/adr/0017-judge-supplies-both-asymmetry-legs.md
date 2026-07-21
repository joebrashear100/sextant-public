# 0017 - Judge supplies both asymmetry legs; downside derived from the floor

- **Status:** Accepted
- **Date:** 2026-07-02
- **Decider(s):** tech-lead, sr-architect

## Context

WS-C made the structural floor derivable from hard fundamentals (cash/share
over price) and WS-B let the `claude -p` judge supply the qualitative overlay.
But the asymmetry the scorecard trades on has two legs, and only one flowed
through to the parts that place and grade trades:

- `structural_floor_pct` feeds the floor criterion and the Stage-3 disqualifier.
  The judge could set it (it is in `OVERLAY_FIELDS`).
- `downside_to_floor_pct` (the loss down to that floor) feeds Kelly sizing, the
  Monte-Carlo go-live gate, and predicted EV. It was derived **only** from a
  hard cash/shares floor in `_derive_from_facts`, and `upside_to_target_pct`
  came **only** from a catalyst fact's `expected_magnitude_pct`.

Consequence: a name whose floor or upside existed only in the judge's estimate
(a pipeline-priced biotech with no cash floor; an M&A deal-price floor) could
score >=7/12 and look deployable, yet be silently dropped from the risk gate
(`up`/`down` None -> skipped in `_trade_specs`) and record a null EV. Biotech,
the track least likely to carry a hard cash floor or a stated catalyst
magnitude, was hit hardest - so the most autonomous track produced the least
gate-eligible output.

## Decision

1. The judge model (`AsymmetricJudgment`) gains `upside_to_target_pct` (plus an
   `upside_basis`), and `OVERLAY_FIELDS` carries it, so the judge can supply the
   favorable-case magnitude when no catalyst fact states one. The seven
   per-track judge prompts get the matching instruction, conservative by default
   (leave unset when the facts do not support a magnitude).
2. `_derive_from_facts` derives `downside_to_floor_pct` from whichever
   `structural_floor_pct` is present **after** the overlay merge, but only when
   the downside leg is otherwise absent - a hard-derived downside is never
   overwritten.
3. When both a hard floor and a judge floor exist, the hard floor is
   authoritative: `_derive_from_facts` re-asserts it after the overlay merge, so
   scoring and sizing always read the same number.

Net: judge-supplied floors and upsides now flow all the way through to sizing,
the gate, and calibration, instead of earning points and then vanishing.

## Options considered

1. **Leave it** - hard-data-only asymmetry. Rejected: guts the biotech track and
   any M&A name without a cash floor, contradicting the autonomous-core goal.
2. **Have the judge emit `downside_to_floor_pct` directly.** Rejected: a floor
   and the loss down to it are one fact; deriving the downside from the floor
   keeps them consistent and gives the LLM one number to estimate, not two that
   must agree.
3. **Derive the downside from the floor post-merge (chosen)** - one place, fills
   only when the leg is missing, no schema surface for an inconsistent pair.

## Consequences

- Positive: both asymmetric tracks reach the gate and the calibration edge
  summary on judge-supplied evidence; EV is populated for deal-price and
  pipeline names.
- Negative: EV for judge-floored names inherits the LLM's magnitude estimates -
  intended for an LLM-judge-heavy system, but calibration must be read with the
  judge's estimation error in mind, not only its probability.
- Neutral: the hard-derived downside leg is never overwritten; when hard
  fundamentals are present they still set both legs.

## Follow-ups

- None outstanding. Hard-data floor authority (decision 3) was added in the same
  change series, closing the one gap this ADR originally left open.

## References

- ADR-0015 (judge backend), ADR-0016 (fundamentals + biotech calendar).
- `discovery_v2._derive_from_facts`, `agents/judge.py` (`OVERLAY_FIELDS`),
  `autopilot._trade_specs`, `order_prediction.predicted_ev_pct`.
