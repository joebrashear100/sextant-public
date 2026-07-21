# 0028 — Survival hardening for unattended multi-year operation

- **Status:** Accepted
- **Date:** 2026-07-03
- **Decider(s):** tech-lead, portfolio-architect

## Context

A machine you set and forget for years fails quietly, not loudly: a cron stops
firing, the judge's OAuth token expires (the known 401), the store corrupts, or the
disk fills with logs. None of these crash a run - they just silently stop the machine
from learning, and you find out months later. Phase 6 adds the watchdog + hygiene
that makes multi-year unattended operation safe.

## Decision

- **Watchdog** (`orchestration/healthcheck.py` + `finforge doctor`). A pure
  `run_healthcheck` reasons over the store's integrity and primitives the CLI feeds
  it, returning a structured verdict:
  - `db_integrity` (critical) - SQLite `PRAGMA integrity_check`.
  - `cron_freshness` (critical) - the machine has run within `--max-staleness-hours`
    (default 48), read from a heartbeat file the daily cron stamps. A silent cron is
    the main failure mode, so this is the headline check.
  - `broker_config` (critical) - Alpaca creds present.
  - `judge_auth` (WARNING, not fatal) - an optional `claude -p` probe; a 401 only
    warns, because the loop already degrades to mechanical-only without the judge.
  `finforge doctor` exits nonzero when any critical check fails, so cron can alert.
- **Heartbeat** - `autopilot_daily.sh` writes an ISO timestamp to
  `data/lab/heartbeat.txt` after each run; `doctor` reads it. Presence + freshness is
  the proof-of-life.
- **Backups** - `reconcile_daily.sh` copies `evidence.db` to a dated
  `data/backups/evidence-YYYYMMDD.db` after grading and prunes to the last 14, so a
  corrupt/lost store is recoverable without unbounded disk growth.
- **Log rotation** - `autopilot_daily.sh` truncates `autopilot.log` to its last 10k
  lines once it passes 20k, so years of daily runs never fill the disk.

## Why pure check + CLI-side I/O

Keeping `run_healthcheck` free of file/env/subprocess I/O (the CLI reads the
heartbeat, checks env, optionally probes the judge, and passes primitives in) makes
every failure mode - missing heartbeat, stale heartbeat, missing creds, 401 -
deterministically unit-testable without touching the real environment. The one
genuinely external signal (judge auth) is opt-in and non-fatal.

## Options considered

1. **Pure watchdog + heartbeat/backup/rotation in the crons (selected).** Testable,
   cron-alertable, and covers the actual silent-failure modes.
2. **A long-running daemon that monitors itself (rejected).** Contradicts the repo's
   deliberate no-daemon design (ADR-0014); a daemon is itself a thing that can die
   silently. A stateless check the cron runs each cycle is more robust.
3. **mtime-based freshness (rejected).** A heartbeat file with an explicit ISO
   timestamp is unambiguous and testable; mtime is fragile across copies/touches.

## Consequences

- **Positive:** silent rot (dead cron, expired token, corrupt DB, full disk) is
  surfaced within a day and alertable; the store is recoverable from dated backups;
  disk stays bounded over years. All failure modes are unit-tested.
- **Negative:** `doctor` only runs when the cron runs - if the cron itself never
  fires, the freshness check can only be seen by a human or an external monitor
  reading the heartbeat/exit code (a truly independent external heartbeat is a noted
  follow-up). Judge-auth and provider-drift probing are minimal (auth is opt-in;
  drift is not yet a check).
- **Neutral:** backups are plain file copies of a single-writer SQLite store (safe
  post-reconcile, outside the lock window).

## References

- `orchestration/healthcheck.py`; CLI `doctor`; `scripts/autopilot_daily.sh`
  (heartbeat + rotation), `scripts/reconcile_daily.sh` (backups).
- ADR-0014 (local cron, no daemon), ADR-0015 (judge 401 fail-soft). Road-to-100%
  plan Phase 6.
