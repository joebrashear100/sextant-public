# Runbook — nightly structural integrity audit

- **Owner:** system (unattended cron); owner reviews on alert or spot-check
- **Schedule:** cron, nightly
- **Last reviewed:** 2026-07-03

## Purpose

Catches drift a human would otherwise have to go looking for: look-ahead bugs in fact
timestamps (the exact shape ADR-0031's manual audit found twice — FRED, finance_toolkit),
the paper-broker pin quietly changing, and CLI commands that exist with zero documentation
anywhere. See ADR-0032 for the full design rationale and the false-positive-avoidance
reasoning behind each check.

## Trigger

`scripts/audit_nightly.sh` via cron, nightly (any off-hours slot; unlike
`autopilot_daily.sh`/`reconcile_daily.sh` this has no market-hours dependency).

## Pre-conditions

- Alpaca paper keys: `~/.config/alpaca-mcp/alpaca.env` (only needed because the paper-pin
  check constructs real broker objects; no order-placing capability is touched).
- Headless Claude auth for the semantic pass, same mechanism as the judge (ADR-0015):
  either keychain OAuth reachable from cron, or a long-lived token in
  `~/.config/finforge/claude_oauth.env` (`CLAUDE_CODE_OAUTH_TOKEN=...`, chmod 600, minted
  once via `claude setup-token`). **If this is missing or expired, the semantic pass fails
  loudly in the log/report as a tool failure — it will never misreport an auth failure as
  a doc-drift finding** (verified; see ADR-0032's self-audit section).
- Shared DB lock (`/tmp/finforge-db.lock.d`) — serialized against
  `autopilot_daily.sh`/`reconcile_daily.sh`, same convention.

## Procedure

1. Acquire the shared DB lock (skip this run, exit 75, if not acquired within ~5 minutes).
2. **Mechanical pass:** `finforge audit --db data/evidence.db` — three deterministic
   checks (`period_end_lookahead`, `paper_broker_pin`, `cli_docs_alignment`). Writes a P1
   alert via the store's `AlertRouter` (ntfy, if `FINFORGE_NTFY_TOPIC` is set) only if
   unhealthy — silence on the happy path is intentional, not a sign it didn't run.
3. **Semantic pass:** `claude -p`, model `claude-sonnet-5`, `--effort max`,
   `--allowedTools "Read Grep Glob"` (no Edit/Write/Bash reachable — structurally cannot
   change anything), `--permission-mode bypassPermissions` (required for unattended cron;
   authorized by the owner specifically because the tool surface is read-only). Compares
   README/architecture/onboarding prose against the actual current code. Writes
   `data/audit-reports/YYYY-MM-DD.md`; the literal sentinel `NO FINDINGS` is the expected
   common case.
4. Write `data/lab/audit_heartbeat.txt` (separate from autopilot's heartbeat, so this
   cadence's freshness is independently checkable).
5. Append to `data/lab/audit_nightly.log`; rotate past 20,000 lines. Keep only the last 30
   dated reports under `data/audit-reports/`.

## Success criteria

- Log shows `audit_nightly: clean` (both passes healthy/NO FINDINGS).
- `data/lab/audit_heartbeat.txt` has a fresh timestamp.
- No P1 alert delivered.

## Failure modes

| Symptom | Likely cause | Fix |
|---|---|---|
| `mechanical_ok=0`, `period_end_lookahead` failing | A provider fixed/broke ADR-0031 `observed_at` discipline | Read the finding's detail (source/ticker/period/observed_at); fix the provider's `observed_at` derivation, not the check |
| `mechanical_ok=0`, `paper_broker_pin` failing | A refactor changed `AlpacaBroker`/`AlpacaReadClient`'s default `base_url` | **Stop and investigate immediately** — this is the single highest-consequence check in the system. Revert the change; do not silence the check |
| `mechanical_ok=0`, `cli_docs_alignment` failing (warning only) | A new `@app.command()` was added without an onboarding.md mention | Add it to the "Command surface" bullet — see the `audit` command's own entry for the shape |
| Log shows `WARN: semantic pass exited N — tool failure, NOT a finding` | Auth expired/unreachable (same failure mode as the judge, ADR-0015) | `echo 'Reply {"ok":true}' | claude -p --output-format json`; if it 401s, re-mint via `claude setup-token` into `~/.config/finforge/claude_oauth.env` |
| `audit_nightly: could not acquire DB lock; skipping this run` (exit 75) | Contention with autopilot/reconcile, or a stale lock after a hard kill | `rmdir /tmp/finforge-db.lock.d` if confirmed stale (no other script actually running) |
| Semantic pass report has real content but reads as a stretch, not a real mismatch | The prompt's uncertainty guard should have suppressed it but didn't | Note it in this runbook as a prompt-tuning follow-up; do not treat a single soft miss as license to loosen the guard — false positives compound, one miss does not |

## Recovery

- Re-run directly: `./scripts/audit_nightly.sh` (idempotent; safe to re-run any time).
- Mechanical pass alone, for a fast manual check: `finforge audit --db data/evidence.db`.
- Pause: comment the cron line (`crontab -e`) — same procedure as the placement loop's
  kill switch, but this has no equivalent "kill switch" of its own since it never places
  or mutates anything beyond its own log/report files.

## Related

- ADR: ADR-0032 (design rationale, false-positive calibration, the audit-tool-audits-itself
  section)
- Code: `packages/orchestration/src/finforge_orchestration/audit.py`, `scripts/audit_nightly.sh`
- Tests: `packages/orchestration/tests/test_audit.py`
- Related runbook: `docs/runbooks/go-live-paper.md` (the placement loop this audit does not
  touch or gate — auditing only, no remediation)
