# Rules (placeholder — to be replaced by CopilotFin import)

This file is a **placeholder** for the source-of-truth hard rules from CopilotFin's `investments/rules.md`. The Portfolio Architect persona is responsible for importing the real document during Phase 0 deliverable 0.12.

Each rule below corresponds to a typed predicate in `packages/rules/src/finforge_rules/predicates/`. The predicate signature:

```python
def check(state: TradingStateSnapshot, action: ProposedAction) -> RuleCheckResult: ...
```

Returns a `RuleCheckResult` with `passed: bool`, `severity: Literal["block", "warn", "advisory"]`, and `rationale: str`.

## Rule categories

### Position rules

- **R-001 Never sell VOO.** Absolute. No override.
- **R-002 Never let any single position exceed N% of account NAV.** Block on entry; warn on appreciation.
- **R-003 Never average down on a position past its written invalidation criterion.** Block.
- **R-004 Maintain emergency fund floor.** Block any sell that would withdraw from emergency fund.

### Trade rules

- **R-005 No buy without a written thesis.** Block.
- **R-006 No buy without a written invalidation criterion.** Block.
- **R-007 No sell within 30 days of buy without wash-sale check.** (Phase 3) Block until check passes.
- **R-008 No buy in last hour of trading.** Warn (not block — discretion allowed).

### Catalyst rules

- **R-009 No new entry T-7 days from binary catalyst.** Block.
- **R-010 No exit T-3 days before catalyst without fresh re-evaluation.** Warn.

### Behavioral rules (Phase 3 detection, but encoded now)

- **R-011 Cooling-off period after >5% single-trade loss.** Block new buys for 24h.
- **R-012 Overtrading guardrail: 30-day trade count vs baseline.** Warn.

### Compliance rules

- **R-013 Audit log every override.** Sr Architect-enforced; not a runtime block.
- **R-014 Two-person rule for overrides above $X size.** N/A solo dev (record-only).

## Override semantics

| Rule | Severity | Overridable | Audit required |
|---|---|---|---|
| R-001 (sell VOO) | block | No | N/A |
| R-002 (concentration) | block | Yes (with rationale) | Yes |
| R-003 (average down past invalidation) | block | Yes (must restate thesis) | Yes |
| R-004 (emergency fund) | block | No | N/A |
| R-005 (no buy without thesis) | block | No | N/A |
| R-006 (no buy without invalidation) | block | No | N/A |
| R-008 (last hour trading) | warn | Yes (discretion) | No |
| R-009 (T-7 catalyst) | block | Yes (rationale) | Yes |
| R-010 (T-3 exit) | warn | Yes | No |
| R-011 (cooling off) | block | Yes (rationale) | Yes |
| R-012 (overtrading) | warn | Yes | No |

When an override is exercised, `overrides` table row is written with:

```
override_id, rule_id, action_id, user, timestamp, rationale, audit_hash
```
