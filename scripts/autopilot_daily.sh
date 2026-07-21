#!/usr/bin/env bash
# Daily autopilot driver (ADR-0014). Runs after the US open each weekday via cron:
# widens the catalyst funnel from the live connectors, judges the qualitative
# overlay (claude -p backend, ADR-0015), risk-gates via Monte Carlo, and runs one
# autotrade cycle on the PAPER account. Placement still requires the kill switch
# to be ARMED in the DB (`finforge autotrade --enable`, a one-time human action).
#
# Serialized against reconcile_daily.sh with an atomic mkdir lock on the shared
# evidence.db (flock(1) does not exist on macOS). Stale lock after a hard kill:
# `rmdir /tmp/finforge-db.lock.d`.
set -euo pipefail
cd "$HOME/sextant"

export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"

# Alpaca paper keys — single source of truth, shared with the MCP + broker.
if [[ -f "$HOME/.config/alpaca-mcp/alpaca.env" ]]; then
  set -a; source "$HOME/.config/alpaca-mcp/alpaca.env"; set +a
fi

# Headless Claude auth for the judge (ADR-0015). If keychain OAuth is not
# reachable from cron, mint a token once with `claude setup-token` and store
# `CLAUDE_CODE_OAUTH_TOKEN=...` here:
if [[ -f "$HOME/.config/finforge/claude_oauth.env" ]]; then
  set -a; source "$HOME/.config/finforge/claude_oauth.env"; set +a
fi

# Alerting channel (ntfy) - doctor/autopilot/reconcile P0/P1 pushes need the
# topic in the cron environment or alerts persist to the DB but page no one.
if [[ -f "$HOME/.config/finforge/finforge.env" ]]; then
  set -a; source "$HOME/.config/finforge/finforge.env"; set +a
fi

export FINFORGE_FIXTURE_MODE=0
export FINFORGE_JUDGE_BACKEND=claude_cli  # headless Claude Code CLI judge (ADR-0015)
# Judge model pinned deliberately (2026-07-21): Fable 5 at low effort. On the
# published effort curves Fable-low outscores Opus/Sonnet at any effort for
# comparable per-task cost, and the judge is the one quality-critical call in
# the loop. Pinning also keeps calibration comparable - a CLI default change
# must never silently switch the judge's model. Timeout raised for Fable's
# longer turns.
export FINFORGE_JUDGE_MODEL=claude-fable-5
export FINFORGE_JUDGE_EFFORT=low
export FINFORGE_JUDGE_TIMEOUT_SEC=300

# Live news via the Alpaca News API (2026-07-21): rides the same keys as
# quotes/broker, no new vendor. Evidence freshness is the top ingredient in
# every superforecaster-parity system (ForecastBench), and this feed was dead
# (FINFORGE_NEWS_API_URL unset) since Phase 5 - the judge never saw a headline.
export FINFORGE_NEWS_TRANSPORT=alpaca

# Live evidence extra: yfinance is kept out of the hermetic lockfile (mypy
# override only, like anthropic/instructor), so ensure it is present or the
# per-ticker quote + fundamentals pull silently ingests nothing (0 deployable).
./.venv/bin/python -c "import yfinance" 2>/dev/null || uv pip install -q yfinance

LOCKDIR="/tmp/finforge-db.lock.d"
acquired=0
for _ in $(seq 1 60); do  # wait up to ~5 minutes, matching one cycle's worst case
  if mkdir "$LOCKDIR" 2>/dev/null; then acquired=1; break; fi
  sleep 5
done
if [[ "$acquired" != 1 ]]; then
  echo "autopilot_daily: could not acquire DB lock; skipping this run" >&2
  exit 75
fi
trap 'rmdir "$LOCKDIR" 2>/dev/null || true' EXIT

mkdir -p data/lab views
{
  echo "===== autopilot_daily $(date '+%Y-%m-%d %H:%M %Z') ====="
  echo "claude cli: $(command -v claude || echo 'NOT FOUND — judge will fall back')"
  ./.venv/bin/finforge --json-logs autopilot \
    --db data/evidence.db \
    --live-paper --judge \
    --output views/candidates.md
  # Heartbeat for the watchdog (Phase 6): a fresh timestamp proves the cron fired.
  date -u +%Y-%m-%dT%H:%M:%S+00:00 > data/lab/heartbeat.txt
  # Watchdog: nonzero exit + XX lines flag a silent-rot condition for alerting.
  ./.venv/bin/finforge --json-logs doctor --db data/evidence.db || \
    echo "WARN: doctor reported UNHEALTHY"
  echo
} >> data/lab/autopilot.log 2>&1

# Log rotation: keep the tail bounded so years of daily runs never fill the disk.
if [[ -f data/lab/autopilot.log ]] && [[ "$(wc -l < data/lab/autopilot.log)" -gt 20000 ]]; then
  tail -n 10000 data/lab/autopilot.log > data/lab/autopilot.log.tmp && \
    mv data/lab/autopilot.log.tmp data/lab/autopilot.log
fi
