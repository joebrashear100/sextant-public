# Runbook — autonomous paper trading (go-live, monitor, kill)

The daily loop after ADR-0013/0014/0015/0016. Everything is paper-only: the
broker is hard-pinned to `paper-api.alpaca.markets` and a live account is
unreachable from this codebase.

## The daily rhythm (all times Eastern, weekdays)

| When | What | Script |
|---|---|---|
| 09:45 | Widen funnel (EDGAR, biotech calendar, scrapers) → ingest quotes/fundamentals → `claude -p` judge overlay → Monte-Carlo gate → one autotrade cycle | `scripts/autopilot_daily.sh` |
| 16:30 | Reconcile fills/voids/exits against Alpaca, grade catalyst resolutions, regenerate `views/outcomes.md` + `views/calibration.md` | `scripts/reconcile_daily.sh` |
| 16:35 | Strategy-lab probes (separate system, own ledger) | `scripts/lab_daily.sh` |
| 02:00 | Structural integrity audit (look-ahead bugs, paper-broker pin, doc drift) — audit only, never remediates. See `docs/runbooks/audit-nightly.md` (ADR-0032) | `scripts/audit_nightly.sh` |

## Go-live checklist (one time)

1. Keys exist: `~/.config/alpaca-mcp/alpaca.env` with `ALPACA_API_KEY`
   (PK-prefixed = paper) and `ALPACA_SECRET_KEY`.
   - Live evidence extra: `yfinance` is kept out of the hermetic lockfile, so the
     venv needs it (`uv pip install yfinance`) for the quote + fundamentals pull.
     `autopilot_daily.sh` ensures it each run; without it the evidence step
     ingests nothing and no candidate ever becomes deployable.
2. Judge auth (one of):
   - Verify interactive OAuth reaches the CLI headlessly:
     `echo 'Reply {"ok":true}' | claude -p --output-format json` → expect
     `"is_error":false`. If it 401s (keychain unreachable from headless
     contexts), then:
   - Mint a long-lived token once: `claude setup-token`, then save it as
     `CLAUDE_CODE_OAUTH_TOKEN=<token>` in
     `~/.config/finforge/claude_oauth.env` (chmod 600). The cron scripts
     source that file automatically.
3. Arm the kill switch (the loop is dormant until this):
   `./.venv/bin/finforge autotrade --enable`
4. Install cron (idempotent):
   ```
   45 9  * * 1-5  $HOME/sextant/scripts/autopilot_daily.sh
   30 16 * * 1-5  $HOME/sextant/scripts/reconcile_daily.sh
   0  2  * * *    $HOME/sextant/scripts/audit_nightly.sh
   ```
5. First morning: watch `data/lab/autopilot.log`; confirm a brief lands in
   `views/candidates.md` and (if anything cleared the gate) orders appear in
   the Alpaca paper account.

## Kill switch

- **Stop placing now:** `./.venv/bin/finforge autotrade --disable` — takes
  effect on the next cycle; nothing in-flight is affected (day orders expire).
- Pause everything: `crontab -e`, comment the two lines.

## Monitoring

- `./.venv/bin/finforge view outcomes` — every placed order: prediction vs
  fill vs exit vs resolution.
- `./.venv/bin/finforge view calibration` — Brier score, per-criterion
  hit-rate, predicted-vs-realized curve, edge summary. This is the "is my
  framework finding an edge?" page; it stays withheld until enough trades
  have resolved (`min_sample`).
- `data/lab/autopilot.log` — dated block per run.
- ntfy push (optional): export `FINFORGE_NTFY_TOPIC` in the env the cron
  scripts source.

## When something breaks

- **Lock stuck** (hard-killed run): `rmdir /tmp/finforge-db.lock.d`.
- **Judge failing / claude CLI logged out:** cycles degrade to
  mechanical-only scoring (almost nothing deploys — by design). Re-auth with
  `claude` interactively, check `data/lab/autopilot.log` for the fallback line.
- **Missed runs:** the Mac was asleep at fire time; cron does not catch up.
  Run the script by hand — every step is idempotent.
- **Wrong/stale positions:** `finforge reconcile` is safe to re-run any time;
  it is read-only against the broker and idempotent in the store.
- **DB corruption:** restore per `docs/runbooks/db-snapshot.md`, then
  `finforge reconcile` to re-grade from the broker's record.
