# Philosophy (placeholder — to be replaced by CopilotFin import)

This file is a **placeholder** for the source-of-truth philosophy doc from CopilotFin's `investments/philosophy.md`. The Portfolio Architect persona is responsible for importing the real document during Phase 0 deliverable 0.12.

The notes below are the operating philosophy that informs every agent prompt and every framework decision until the real doc is imported.

## Anchor

**Boring core, asymmetric edges.** The bulk of capital sits in low-cost broad-market exposure (VOO and similar). Active risk is taken only when the expected payoff is asymmetric — small downside, large upside, with a clear catalyst and a written invalidation.

## Asymmetry

A trade is worth taking only if:

- The **downside** is bounded and known (max loss size, time horizon).
- The **upside** is materially larger than the downside under a plausible scenario.
- The **probability of the favorable scenario** is high enough that EV is positive even after accounting for reasonable error in P estimation.
- The **trigger** is explicit (catalyst date or threshold).
- The **invalidation** is written (what observation makes us wrong, in advance).

## Provenance over conviction

Every claim must be traceable. "I believe X" is not an input to a decision; "Source S, dated D, says Y" is. The system measures itself by how well its provenance chains hold up under audit.

## EV discipline

Outcomes are not the test of decisions. Decisions are tested by the **process** that produced them. A losing trade with high-EV process is better than a winning trade with low-EV process. The backtest engine (Phase 3) measures process quality via calibration, not just hit rate.

## Behavioral honesty

The system is designed to detect and surface its operator's behavioral biases (anchoring, loss aversion, narrative momentum, overtrading) — not to flatter them. Behavioral alerts are P1 advisories that interrupt the user with friction, by design.

## Cutover commitment

CopilotFin's living docs (positions, catalysts, trade-log, lessons-learned) are the source-of-truth for the rebuild's typed records. Migration is one-way: after Phase 2 cutover, edits flow through finforge's typed API, not by hand-editing markdown.
