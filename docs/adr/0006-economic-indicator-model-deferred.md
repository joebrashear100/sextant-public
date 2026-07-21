# 0006 — `EconomicIndicator` Fact subtype deferred to MVP; FRED data uses `FundamentalMetric` for now

- **Status:** Accepted (revisit at MVP Sprint 5)
- **Date:** 2026-05-15
- **Decider(s):** portfolio-architect, tech-lead

## Context

`finforge_core.enums.FactKind` includes `ECONOMIC_INDICATOR` for FRED-style data (VIX, yield-curve, GDP, etc.) but the corresponding Pydantic model was not built in the POC. The MVP provider scaffold for `providers/fred/` needed to emit *something* typed in the meantime.

## Decision

**Re-use `FundamentalMetric`** with `metric_name` prefixed `"fred:"` (e.g. `metric_name="fred:VIXCLS"`) and `ticker="__macro__"` for sentinel grouping. The `regime/` package queries by this pattern.

A proper `EconomicIndicator(_FactBase)` subtype with fields `series_id`, `value`, `period`, `units`, `revision_count` will land in MVP Sprint 5–6 (FF-0029 expansion). Until then, the FRED provider bridges via `FundamentalMetric`.

## Options considered

1. **Re-use FundamentalMetric (selected for POC).** Zero schema work. Acceptable encoding.
2. **Build EconomicIndicator now.** Correct long-term, but holds up the POC for a model that's nice-to-have.
3. **Refuse to ship FRED until model exists.** Would block macro work for the rest of the system.

## Consequences

- Positive:
  - FRED provider ships in MVP without core-model churn.
  - Regime overlay queries work via the bridge.
- Negative:
  - One more thing to migrate when `EconomicIndicator` lands.
  - `regime/tag.py::_latest_metric` queries with `ticker = '__macro__'` — a magic value documented in this ADR.
- Neutral:
  - Discriminator validation still works (FundamentalMetric is a valid Fact subtype).

## Follow-ups

- MVP Sprint 5–6: build `EconomicIndicator` model + migrate FRED provider + regime queries.
- Migration script: re-encode existing fred:* `FundamentalMetric` rows as `EconomicIndicator`.
