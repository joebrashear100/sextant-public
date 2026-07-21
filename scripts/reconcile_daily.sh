#!/usr/bin/env bash
# Daily reconciliation driver (ADR-0013/0014). Runs after the US close each
# weekday via cron: grades placed paper orders against Alpaca (fills, voids,
# exits, catalyst resolutions), then regenerates the learning views. Read-only
# against the broker.
#
# Serialized against autopilot_daily.sh with the same atomic mkdir lock.
set -euo pipefail
cd "$HOME/sextant"

export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"

if [[ -f "$HOME/.config/alpaca-mcp/alpaca.env" ]]; then
  set -a; source "$HOME/.config/alpaca-mcp/alpaca.env"; set +a
fi

# Alerting channel (ntfy) - doctor/autopilot/reconcile P0/P1 pushes need the
# topic in the cron environment or alerts persist to the DB but page no one.
if [[ -f "$HOME/.config/finforge/finforge.env" ]]; then
  set -a; source "$HOME/.config/finforge/finforge.env"; set +a
fi

LOCKDIR="/tmp/finforge-db.lock.d"
acquired=0
for _ in $(seq 1 60); do
  if mkdir "$LOCKDIR" 2>/dev/null; then acquired=1; break; fi
  sleep 5
done
if [[ "$acquired" != 1 ]]; then
  echo "reconcile_daily: could not acquire DB lock; skipping this run" >&2
  exit 75
fi
trap 'rmdir "$LOCKDIR" 2>/dev/null || true' EXIT

mkdir -p data/lab views
{
  echo "===== reconcile_daily $(date '+%Y-%m-%d %H:%M %Z') ====="
  # Sync the mechanical lab's closed trades into the store FIRST so the reconcile
  # pass below relearns structure edge from the lab's high-frequency outcomes too
  # (Phase 2). Best-effort: a missing ledger must not abort reconciliation.
  ./.venv/bin/finforge --json-logs ingest-lab --db data/evidence.db || true
  ./.venv/bin/finforge --json-logs reconcile --db data/evidence.db
  ./.venv/bin/finforge --json-logs view outcomes --db data/evidence.db -o views/outcomes.md
  ./.venv/bin/finforge --json-logs view calibration --db data/evidence.db -o views/calibration.md
  ./.venv/bin/finforge --json-logs view structure-edge --db data/evidence.db -o views/structure_edge.md
  # Backup the store after grading (Phase 6), then keep only the last 14 backups so
  # a corrupt/lost evidence.db is recoverable without unbounded disk growth.
  mkdir -p data/backups
  cp data/evidence.db "data/backups/evidence-$(date -u +%Y%m%d).db" 2>/dev/null || true
  ls -1t data/backups/evidence-*.db 2>/dev/null | tail -n +15 | xargs -r rm -f
  echo
} >> data/lab/autopilot.log 2>&1
