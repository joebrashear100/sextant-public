#!/usr/bin/env bash
# Nightly integrity audit (ADR-0032). Two independent passes:
#
#   1. Mechanical (`finforge audit`) — deterministic, zero LLM cost: look-ahead
#      bugs, paper-broker-pin drift, CLI/doc alignment. Exits nonzero on any
#      critical failure; also writes a P1 alert via the store's AlertRouter.
#   2. Semantic (`claude -p`, Sonnet 5, max effort) — the drift a deterministic
#      check cannot see: prose claims in README/architecture/onboarding vs. the
#      actual current code. Restricted to Read/Grep/Glob ONLY (--allowedTools) -
#      it structurally cannot edit, write, or run shell commands, so a bad or
#      manipulated response can produce a wrong REPORT, never a wrong CHANGE.
#      Report-only, always: this script never applies anything it finds.
#
# Both passes are calibrated to avoid false positives (see audit.py's and this
# script's own docstrings) — an audit nobody trusts because it cries wolf is
# worse than no audit. Silence (mechanical: HEALTHY; semantic: "NO FINDINGS")
# is the expected common case, not a sign the audit didn't run.
#
# Serialized against autopilot_daily.sh/reconcile_daily.sh with the same
# atomic mkdir lock (the mechanical pass's alert write touches the shared DB).
set -euo pipefail
cd "$HOME/sextant"

export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"

if [[ -f "$HOME/.config/alpaca-mcp/alpaca.env" ]]; then
  set -a; source "$HOME/.config/alpaca-mcp/alpaca.env"; set +a
fi

# Headless Claude auth for the semantic pass (same mechanism as the judge,
# ADR-0015). If keychain OAuth is not reachable from cron, mint a token once
# with `claude setup-token` and store CLAUDE_CODE_OAUTH_TOKEN=... here:
if [[ -f "$HOME/.config/finforge/claude_oauth.env" ]]; then
  set -a; source "$HOME/.config/finforge/claude_oauth.env"; set +a
fi

# Alerting channel (ntfy) - doctor/autopilot/reconcile P0/P1 pushes need the
# topic in the cron environment or alerts persist to the DB but page no one.
if [[ -f "$HOME/.config/finforge/finforge.env" ]]; then
  set -a; source "$HOME/.config/finforge/finforge.env"; set +a
fi

LOCKDIR="/tmp/finforge-db.lock.d"
# Held only around the mechanical pass (the one part that touches the shared
# DB - facts read, an alert write if unhealthy). Released before the semantic
# pass starts: that pass never touches the DB, and at --effort max it can run
# for minutes - holding a DB lock that long for no reason would needlessly
# block autopilot_daily.sh/reconcile_daily.sh if their schedules ever
# overlapped with this one's. The EXIT trap stays armed as a safety net for
# an unexpected death during the mechanical pass; rmdir on an already-removed
# dir is a harmless no-op, so releasing early and again at EXIT is safe.
trap 'rmdir "$LOCKDIR" 2>/dev/null || true' EXIT

mkdir -p data/lab data/audit-reports
{
  echo "===== audit_nightly $(date '+%Y-%m-%d %H:%M %Z') ====="

  echo "--- mechanical pass (finforge audit) ---"
  acquired=0
  for _ in $(seq 1 60); do
    if mkdir "$LOCKDIR" 2>/dev/null; then acquired=1; break; fi
    sleep 5
  done
  if [[ "$acquired" != 1 ]]; then
    echo "audit_nightly: could not acquire DB lock; skipping this run" >&2
    exit 75
  fi
  mechanical_ok=1
  ./.venv/bin/finforge --json-logs audit --db data/evidence.db || mechanical_ok=0
  rmdir "$LOCKDIR" 2>/dev/null || true

  echo "--- semantic pass (claude -p, sonnet 5, max effort; no DB access, lock already released) ---"
  report_file="data/audit-reports/$(date -u +%F).md"
  semantic_prompt="You are auditing the sextant trading-system repository at $(pwd) for
DOCUMENTATION DRIFT: prose claims in README.md, docs/architecture.md, and
docs/onboarding.md that no longer match the actual code. You have READ-ONLY
tools only (Read, Grep, Glob) - you cannot and must not attempt to edit
anything.

Scope, strictly:
- Compare specific, checkable claims only: package names/counts, module
  responsibilities, described data flow, ADR references, safety-rail
  descriptions (e.g. \"the paper broker is hard-pinned\").
- For each candidate mismatch, verify it yourself by reading the actual
  current source file before reporting it - never rely on general knowledge
  or training data about what the code \"probably\" does.
- Do NOT report style opinions, code quality suggestions, or anything about
  correctness/tests/architecture quality. Only report DOC vs CODE fact
  mismatches.
- Do NOT report CLI command existence or observed_at/period-end sanity -
  both are already covered by an automated check elsewhere; re-reporting
  them here is a duplicate, not a finding.
- If you are not certain - if you would need to guess, or the doc phrasing
  is ambiguous rather than factually wrong - do NOT report it. Silence is
  the correct output when nothing is wrong or you are not sure.

Output format, strictly:
- If you find zero certain mismatches, output exactly the single line:
  NO FINDINGS
- Otherwise, output one Markdown bullet per finding, each in EXACTLY this
  form:
  - **<doc file>:<line>** claims \"<short quote>\" but **<code file>:<line>**
    shows <what is actually there>.
- Output nothing else - no preamble, no summary, no sign-off."

  # Capture exit code explicitly (not by matching output text) — claude -p can
  # print its own error text to stdout on failure (e.g. a 401), which would
  # otherwise leak into $semantic_output ahead of any fallback marker and get
  # misread as a "finding". `|| semantic_exit=$?` is the standard set -e-safe
  # way to capture a failing command's status without aborting the script.
  semantic_exit=0
  semantic_output="$(claude -p "$semantic_prompt" \
    --model claude-sonnet-5 \
    --effort max \
    --allowedTools "Read Grep Glob" \
    --permission-mode bypassPermissions \
    --output-format text 2>>data/lab/audit_nightly.log)" || semantic_exit=$?

  semantic_clean=1
  if [[ "$semantic_exit" != 0 ]]; then
    # A tool failure (e.g. expired auth) must never be reportable as a
    # "finding" - the report says so explicitly, in words a human skimming
    # it later cannot mistake for doc-drift.
    echo "WARN: semantic pass exited $semantic_exit — tool failure, NOT a finding (see log)"
    semantic_clean=0
    {
      echo "# Audit report — $(date -u +%F)"
      echo
      echo "SEMANTIC PASS FAILED TO RUN (exit $semantic_exit) — this is a tool"
      echo "failure (e.g. auth), not a doc-drift finding. See audit_nightly.log."
      echo
      echo "Raw output:"
      echo '```'
      echo "$semantic_output"
      echo '```'
    } > "$report_file"
  elif [[ "$(echo "$semantic_output" | tr -d '[:space:]')" == "NOFINDINGS" ]]; then
    echo "semantic pass: NO FINDINGS"
    {
      echo "# Audit report — $(date -u +%F)"
      echo
      echo "$semantic_output"
    } > "$report_file"
  else
    echo "semantic pass reported findings: $report_file"
    semantic_clean=0
    {
      echo "# Audit report — $(date -u +%F)"
      echo
      echo "$semantic_output"
    } > "$report_file"
  fi

  # Heartbeat: separate from autopilot's, so this cadence's own freshness is
  # independently checkable without disturbing the placement-loop watchdog.
  date -u +%Y-%m-%dT%H:%M:%S+00:00 > data/lab/audit_heartbeat.txt

  if [[ "$mechanical_ok" == 1 && "$semantic_clean" == 1 ]]; then
    echo "audit_nightly: clean"
  else
    echo "audit_nightly: see above — mechanical_ok=$mechanical_ok semantic_clean=$semantic_clean"
  fi
  echo
} >> data/lab/audit_nightly.log 2>&1

if [[ -f data/lab/audit_nightly.log ]] && [[ "$(wc -l < data/lab/audit_nightly.log)" -gt 20000 ]]; then
  tail -n 10000 data/lab/audit_nightly.log > data/lab/audit_nightly.log.tmp && \
    mv data/lab/audit_nightly.log.tmp data/lab/audit_nightly.log
fi

# Keep only the last 30 nightly reports on disk.
ls -1t data/audit-reports/*.md 2>/dev/null | tail -n +31 | xargs -r rm -f
