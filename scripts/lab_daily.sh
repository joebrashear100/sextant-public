#!/usr/bin/env bash
# Daily driver for the strategy lab. Runs after the US close each weekday:
# grades/exits open probe positions, scans for new signals, submits paper orders,
# and appends a dated run to data/lab/daily.log. Paper-only (enforced in the script).
set -euo pipefail
cd "$HOME/sextant"

# Alpaca paper keys (single source of truth — same file the MCP + broker use)
if [[ -f "$HOME/.config/alpaca-mcp/alpaca.env" ]]; then
  set -a; source "$HOME/.config/alpaca-mcp/alpaca.env"; set +a
fi

mkdir -p data/lab
{
  echo "===== lab_daily $(date '+%Y-%m-%d %H:%M %Z') ====="
  ./.venv/bin/python scripts/strategy_lab.py live --place
  echo
} >> data/lab/daily.log 2>&1
