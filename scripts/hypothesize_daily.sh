#!/usr/bin/env bash
# Daily hypothesize driver — the first leg of the daily loop (README):
# hypothesize -> autopilot -> reconcile. Generates + evolves structured
# hypotheses (the strategy factory) so autopilot's meta layer has a populated
# shelf to attribute against. Runs before the open, ahead of autopilot_daily.sh.
#
# Serialized against the other daily scripts with the same atomic mkdir lock
# on the shared evidence.db (flock(1) does not exist on macOS). Stale lock
# after a hard kill: `rmdir /tmp/finforge-db.lock.d`.
set -euo pipefail
cd "$HOME/sextant"

export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"

if [[ -f "$HOME/.config/alpaca-mcp/alpaca.env" ]]; then
  set -a; source "$HOME/.config/alpaca-mcp/alpaca.env"; set +a
fi

if [[ -f "$HOME/.config/finforge/claude_oauth.env" ]]; then
  set -a; source "$HOME/.config/finforge/claude_oauth.env"; set +a
fi

# Alerting channel (ntfy) - doctor/autopilot/reconcile P0/P1 pushes need the
# topic in the cron environment or alerts persist to the DB but page no one.
if [[ -f "$HOME/.config/finforge/finforge.env" ]]; then
  set -a; source "$HOME/.config/finforge/finforge.env"; set +a
fi

export FINFORGE_FIXTURE_MODE=0
export FINFORGE_JUDGE_BACKEND=claude_cli  # headless Claude Code CLI proposer (ADR-0015)
# Proposer pinned to Sonnet 5 (2026-07-21): creative hypothesis generation is
# Sonnet-parity work; the Fable premium is reserved for the judge (autopilot).
# Effort high, not max: on the published curves Sonnet high ~= xhigh on quality,
# and generation (unlike the judge's calibration task) is not effort-fragile.
export FINFORGE_JUDGE_MODEL=claude-sonnet-5
export FINFORGE_JUDGE_EFFORT=high

LOCKDIR="/tmp/finforge-db.lock.d"
acquired=0
for _ in $(seq 1 60); do
  if mkdir "$LOCKDIR" 2>/dev/null; then acquired=1; break; fi
  sleep 5
done
if [[ "$acquired" != 1 ]]; then
  echo "hypothesize_daily: could not acquire DB lock; skipping this run" >&2
  exit 75
fi
trap 'rmdir "$LOCKDIR" 2>/dev/null || true' EXIT

mkdir -p data/lab
{
  echo "===== hypothesize_daily $(date '+%Y-%m-%d %H:%M %Z') ====="
  ./.venv/bin/finforge --json-logs hypothesize --db data/evidence.db
  echo
} >> data/lab/hypothesize.log 2>&1

# Log rotation: same bound as autopilot.log so years of runs never fill the disk.
if [[ -f data/lab/hypothesize.log ]] && [[ "$(wc -l < data/lab/hypothesize.log)" -gt 20000 ]]; then
  tail -n 10000 data/lab/hypothesize.log > data/lab/hypothesize.log.tmp && \
    mv data/lab/hypothesize.log.tmp data/lab/hypothesize.log
fi
