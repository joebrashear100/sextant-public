# Runbook — Alert check

- **Owner:** sr-architect
- **Schedule:** Every 15 minutes during market hours; hourly off-hours
- **Last reviewed:** 2026-05-15 (POC; alerts package live, full alert library is FF-0062 in MVP Sprint 14)

## Purpose

Re-evaluate active positions and catalyst countdowns; emit alerts when thresholds cross.

## Trigger

GitHub Actions cron now; Prefect flow at FF-0113 (Phase 4).

## Pre-conditions

- `data/evidence.db` populated (morning brief has run today)
- `FINFORGE_NTFY_TOPIC` set
- Optional: `FINFORGE_PUSHOVER_*` for failover (Phase 4)

## Procedure

1. For each active position, re-fetch fresh quote facts.
2. Re-run rule predicates (`packages/rules/`) against current state.
3. For any rule check that fails OR any detector that fires, emit alert via `AlertRouter`.
4. Persist alerts to `alerts` table.

## Success criteria

- Alerts persisted to `alerts` table
- For P0 alerts: at least one channel reports success within 30s
- No silent drops (every alert has either `delivered_at` or a logged failure)

## Failure modes

| Symptom | Likely cause | Fix |
|---|---|---|
| ntfy returns non-2xx | server outage | Phase 4: failover to Pushover; manually verify |
| Rule predicate raises | bug in predicate | Filed as P0; revert rule version |
| Alert spam | threshold too tight | Tune in `config/alerts.yaml`; coalesce |

## Recovery

For a missed alert:
```
finforge analyze <ticker>  # forces re-evaluation
# Manual ntfy push if needed:
curl -X POST -H "Title: P0 manual" -H "Priority: 5" \
     https://ntfy.sh/$FINFORGE_NTFY_TOPIC -d "manual replay"
```

## Related

- Code: `packages/alerts/`, `packages/rules/`
- Tests: `packages/alerts/tests/test_alert_router.py`
- ADRs: ADR-0003 (store includes alerts table)
