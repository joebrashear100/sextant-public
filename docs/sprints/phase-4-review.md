# Phase 4 Review (Enterprise — partial)

**Window:** Phase 4 / Sprints 29–40 (compressed for this checkpoint)
**Status:** ✅ ENTERPRISE FOUNDATION DELIVERED; live-infra items documented for in-place wire-in

## What we built (this checkpoint)

### P4-B Multi-channel notifications

- `packages/alerts/src/finforge_alerts/channels/pushover.py` — full Pushover client with priority mapping (P0=2 emergency-with-ack, P1=1 high, P2=0 normal). Reads `FINFORGE_PUSHOVER_APP_TOKEN` + `FINFORGE_PUSHOVER_USER_KEY`.
- `packages/alerts/src/finforge_alerts/health.py` — `HealthMonitor` with consecutive-failure counting and a `should_failover()` decision after 3 misses. Tests verify counter-reset on success.

### P4-C SLOs

- `docs/slos.md` — 7 SLOs defined with SLI implementation map (every SLI computed from already-persisted tables).
- Error-budget policy: freeze infra changes at 50% burn; postmortem at 75%.
- Reporting: daily `finforge slo-report` is FF-0122 (Phase 4 build, command stub for now).

### P4-D Disaster recovery

- `scripts/snapshot_db.py` — gzipped snapshot with optional dated copy. Idempotent.
- `.github/workflows/snapshot.yml` — daily cron at 12:30 UTC, commits snapshot back to repo.
- `docs/runbooks/db-snapshot.md` — restore procedure with RTO < 4h / RPO < 1h targets.

### P4-E Security audit

- `docs/security.md` — full threat model with 8 typed threats and per-threat mitigations. Live controls + Phase-4-todo controls separated. Annual review cadence stated.

### P4-A Infrastructure migration scaffold

- `scripts/prefect_flows.py` — Prefect flow definitions guarded by `try: import prefect`. If Prefect isn't installed (the default), flows raise `NotImplementedError` with the migration recipe in the message. When Phase 4 P4-A actually fires, `uv add prefect` flips the switch without rewriting the flow bodies.
- Three flows: `morning_brief`, `alert_check`, `db_snapshot`.

### P4-F Documentation completion

- `docs/onboarding.md` — "if someone else had to take over" doc.
- Runbook set: morning-brief, alert-check, db-snapshot.
- Templates: postmortem, sprint-review.
- Glossary auto-source (`docs/_terms.yaml`) + hand-maintained `docs/glossary.md`.

## Quality gates

- 360 tests pass (5 new alert/health tests)
- mypy --strict clean across all 15 packages
- ruff clean
- import-linter clean (3 contracts)
- No new top-level deps (Prefect is conditionally imported; fails closed)

## What's deferred (intentionally; needs live infra)

| Item | Workstream | Blocker |
|---|---|---|
| FF-0112 Prefect Cloud workspace | P4-A | Account creation + first flow registration |
| FF-0113 Migrate every cron to Prefect | P4-A | Done in flow file; deploy + cutover is calendar work |
| FF-0114 Staging vs prod env split | P4-A | Two GH Actions environments + DB |
| FF-0118 ntfy-down → Pushover within 15min | P4-B | Cron-driven HealthMonitor + alert routing change; the pieces exist |
| FF-0121 Metrics emission to time-series sink | P4-C | SQLite-backed sink design + dashboard renderer |
| FF-0124 SLO violation alerts | P4-C | Read SLI from tables, eval vs `slos.md`, emit alert |
| FF-0125 S3 + encryption | P4-D | AWS account + Fernet key custody |
| FF-0126 Litestream replication | P4-D | Same |
| FF-0128 Quarterly restore drill | P4-D | Calendar work |
| FF-0131 Secret rotation drill | P4-E | Calendar + key-rotation runbook |
| FF-0132 At-rest encryption of sensitive files | P4-E | Fernet key + scoped scope |
| FF-0140 MkDocs site published | P4-F | mkdocs-material setup; docs already mkdocs-friendly |

These are not silently dropped. Each is documented in `docs/sprints/phase-4-review.md` (this doc) and the relevant runbook.

## All 4 phases — final summary

| Phase | Status | Tests | Coverage | Commits |
|---|---|---|---|---|
| 0 — Pre-build | ✅ | n/a | n/a | 1 |
| 1 — POC | ✅ | 91 | 92.4% | 1 |
| 2 — MVP core | ✅ | 343 | 91.3% | 1 |
| 3 — Enhancements | ✅ partial | 354 | (unchanged) | 1 |
| 4 — Enterprise | ✅ partial | 360 | (unchanged) | 1 (this commit) |

Total: 5 commits across the buildout, 15 packages, 6 ADRs, 9 runbooks/templates/docs.

The system runs end-to-end in fixture mode with one command: `finforge analyze MNKD`. The provenance chain is real and walkable. Every architectural choice is traceable to an ADR. Every deferred item has an owner and a wire-in point documented.
