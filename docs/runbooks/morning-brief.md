# Runbook — Morning brief

- **Owner:** sr-architect (infrastructure), portfolio-architect (content)
- **Schedule:** Daily 08:00 ET (12:00 UTC, no DST)
- **Last reviewed:** 2026-05-15 (Phase 1 POC)

## Purpose

Generate the day's positions snapshot, scorecard summaries, and catalyst countdown. Surface any P0/P1 alerts. Output written to `views/positions.md`, `views/catalysts.md`, and pushed via the alert router.

## Trigger

Phase 1–3: GitHub Actions cron in `.github/workflows/` (TBD: dedicated workflow per cron). Phase 4 migrates to Prefect Cloud.

## Pre-conditions

- Secrets:
  - `FINNHUB_API_KEY` (live mode)
  - `FRED_API_KEY` (live mode)
  - `ANTHROPIC_API_KEY` (LLM agents)
  - `FINFORGE_NTFY_TOPIC` (delivery)
- DB state: previous-day snapshot present at `data/evidence.db`.
- Upstream: SnapTrade + Copilot reachable; SEC EDGAR responding.

## Procedure

1. `finforge diagnose` (sanity check)
2. For each watchlist ticker: `finforge ingest <T>` (idempotent — writes new facts only)
3. `finforge score <T>` per ticker
4. `finforge analyze <T>` per ticker (full POC pipeline)
5. `finforge view positions -o views/positions.md`
6. `finforge view catalysts -o views/catalysts.md`
7. `finforge view scorecards -o views/scorecards.md`
8. Commit + push generated views (for git history of decisions)
9. Emit a P2 alert "morning brief complete; X recommendations"

## Success criteria

- Exit code 0 from each step
- DB row count for `recommendations` increases by exactly len(watchlist)
- No P0 alerts emitted from the workflow itself (vs. the recommendations)
- Generated views committed; markdown round-trips through `git diff`

## Failure modes

| Symptom | Likely cause | Fix |
|---|---|---|
| Provider returns 429 | rate-limited | Tune `config/providers.yaml`; retry with backoff; log to `api_usage` |
| LLM returns invalid JSON | prompt drift | Bump prompt version, recapture fixture |
| `analyze` fails with `RuntimeError: Scorecard not produced` | facts table empty | Re-run `ingest`; check provider connectivity |
| Cross-check disagrees beyond threshold | upstream price data drift | Investigate; if persistent, file ADR + adjust threshold |

## Recovery

If the brief is missing, manually run:
```
FINFORGE_FIXTURE_MODE=0 finforge analyze MNKD --db data/evidence.db
finforge view positions -o views/positions.md
git add views/positions.md && git commit -m "manual brief recovery" && git push
```

## Related

- Code: `packages/orchestration/graphs/poc.py`, `packages/cli/src/finforge_cli/__main__.py`
- Tests: `packages/orchestration/tests/test_poc_graph.py`
- ADRs: ADR-0001, ADR-0003, ADR-0005
