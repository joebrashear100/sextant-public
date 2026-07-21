# 0014 — Local cron go-live on paper (single DB writer)

- **Status:** Accepted
- **Date:** 2026-07-01
- **Decider(s):** tech-lead, sr-architect

## Context

The autopilot loop is ready to run unattended, but two schedulers were in
play: the GitHub Actions cron in `discovery.yml` (which commits
`data/evidence.db` back to the repo so state survives between CI runs) and
local cron on Joe's Mac (which already drives the strategy lab). Running both
means **two writers on one SQLite file transported through git** — divergent
kill-switch, dedup, and open-position state, plus merge churn on a binary.
Separately, the new `claude -p` judge backend (ADR-0015) authenticates via the
local `~/.claude` OAuth session, which CI does not have.

## Decision

The Mac is the single scheduler and single DB writer. Two cron entries
(weekdays, Eastern local time): `scripts/autopilot_daily.sh` at 09:45 (widen →
judge → risk-gate → place on paper) and `scripts/reconcile_daily.sh` at 16:30
(grade fills/exits/resolutions, regenerate the outcomes + calibration views).
Both serialize on an atomic `mkdir` lock over `evidence.db` (`flock(1)` does
not exist on macOS). The `discovery.yml` schedule is disabled;
`workflow_dispatch` stays as the break-glass path. Placement still requires
the one-time human arming of the kill switch (`finforge autotrade --enable`)
and the Monte-Carlo gate computed fresh each run.

## Options considered

1. **Keep GitHub Actions cron** — free hosting, machine-independent; but
   two-writer DB state via git commits, no `claude -p` OAuth, and secrets
   duplication. Rejected while the judge is CLI-backed and the Mac is on.
2. **Prefect** — the declared Phase-4 target (ADR-0005), but it is still not a
   dependency and its trigger (real calibration data flowing) is only now
   starting. Deferred, not rejected; these scripts map 1:1 onto future flows.
3. **Local cron (chosen)** — matches the lab's proven pattern, one writer,
   inherits the interactive `claude` OAuth, zero new infrastructure.

## Consequences

- Positive: one writer, one source of truth; the judge works without an API
  key; kill switch effective immediately (`finforge autotrade --disable`).
- Negative: the Mac must be awake at 09:45/16:30 ET (cron skips silently when
  asleep — acceptable for a paper system; launchd is the upgrade if not).
- Neutral: CI keeps running tests; only the scheduled autopilot moved.

## Follow-ups

- Revisit Prefect (ADR-0005) once calibration has ≥30 resolved trades.
- Consider launchd agents if missed runs (sleeping Mac) show up in the logs.

## References

- ADR-0005 (Prefect deferral), ADR-0013 (outcome grading), ADR-0015 (judge).
- `docs/runbooks/go-live-paper.md`.
