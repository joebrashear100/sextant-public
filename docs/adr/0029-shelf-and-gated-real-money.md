# 0029 — The verified-edge shelf + quadruple-gated real-money promotion

- **Status:** Accepted
- **Date:** 2026-07-03
- **Decider(s):** joe (owner), tech-lead, portfolio-architect

## Context

This is the machine's payoff and its most consequential surface. Phases 1-6 make the
system autonomously discover, place, grade, meta-learn, evolve, and survive; Phase 7
delivers what all of that is FOR: a shelf of structures with a *verified* edge, and a
deliberate path to put real money behind one. The owner explicitly chose to build the
real-money path (not paper-only) but demanded it be quadruple-gated.

Hard constraint from `~/.claude/CLAUDE.md`: never real money by accident - the paper
broker stays hard-pinned to `paper-api.alpaca.markets`. So the live path had to be a
separate, independently-gated module that nothing autonomous can reach.

## Decision

**The shelf** (`view shelf`) ranks FDR-confirmed structure edges (ADR-0025) by learned
posterior, and lists any real-money promotions. A shelf entry is the strongest claim
the machine makes: confirmed, not merely learned.

**Promotion** (`promotion.promote_to_live`, `finforge promote --live <id>`) records a
`live_money` row ONLY when all four gates hold:
1. the structure is FDR-confirmed (a feature survived BH correction),
2. the Monte-Carlo go-live gate passed (EV>0, ruin<=5% under P-haircut stress),
3. the kill switch is armed, and
4. the operator typed the exact phrase `I ACCEPT REAL MONEY RISK`.
Any unmet gate refuses and names which. Recording a promotion places NO order.

**The live broker** (`brokers.live`) is the only place a live endpoint is reachable,
and only via `build_live_broker`, which enforces THREE MORE independent locks at
construction: `FINFORGE_LIVE_MONEY=1`, a `live_money` promotion row, and an armed kill
switch. `LiveAlpacaBroker` cannot be constructed directly - its ctor demands a private
grant token only `build_live_broker` can mint - so there is no accidental live order.
The $2k cap is re-asserted per order, and every construction and order is logged at
warning level as a P0 event. **Nothing in the autonomous loop calls any of this**; the
daily cron remains 100% paper.

## Why so many independent locks

Paper edge != live edge (slippage, capacity, adverse selection), and a multi-year scan
can still surface a data-mined structure despite FDR (the correction bounds, not
eliminates, false discovery). So real money is gated by *independent* conditions that
must ALL hold, several of them requiring a deliberate human act (typing the phrase,
arming the kill switch, exporting the env var). No single check - and no autonomous
process - can arm real money. This is defense-in-depth against both bad luck and bad
code.

## Options considered

1. **Shelf + quadruple-gated promotion + separately-gated live broker (selected).**
   The real-money capability exists (as the owner chose) but is unreachable without
   multiple deliberate human acts; the paper broker is untouched.
2. **Un-pin the existing paper broker under a flag (rejected).** One flag on the
   proven paper path is one bug away from a live order; a separate module with its own
   grant token is far safer.
3. **Wire live placement into autopilot (rejected outright).** The autonomous loop must
   never place real orders; the last mile is human-only by design.

## Consequences

- **Positive:** the machine now produces its intended output (a ranked, verified-edge
  shelf) and offers a real-money path that is safe by construction - seven independent
  gates across promotion + broker, all tested to BLOCK by default; the paper loop is
  unchanged and never touches any of it.
- **Negative:** the live broker's order path exists in the codebase (a loaded-but-
  seven-times-locked capability); its live HTTP path is necessarily untested against a
  real account (only the gates are tested). Position sizing for live starts at the same
  $2k cap; scaling is a future decision.
- **Neutral:** promotions/shelf are ordinary store rows/views, re-derivable; the whole
  surface is opt-in and human-driven.

## References

- `orchestration/promotion.py`, `orchestration/brokers/live.py`;
  `store/{writers,queries}/promotions.py`; migration `0008_promotions.sql`;
  `finforge_views/shelf.py`; CLI `promote` + `view shelf`.
- ADR-0025 (FDR confirmation - gate 1), the MC go-live gate (gate 2), the kill switch
  (ADR-0014), the paper pin (`brokers/alpaca.py`). Road-to-100% plan Phase 7.
