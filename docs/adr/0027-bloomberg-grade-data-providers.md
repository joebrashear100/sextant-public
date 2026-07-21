# 0027 — Bloomberg-grade data providers (news + analyst actions)

- **Status:** Accepted
- **Date:** 2026-07-03
- **Decider(s):** tech-lead, portfolio-architect

## Context

The meta machine scores far better with richer signal: the judge and the scorecard's
mispricing / institutional-tailwind / precedent criteria are stronger when they can
see news (guidance cuts, deal chatter) and sell-side actions (upgrades, downgrades,
price-target moves). Phase 5 widens the data surface toward a "Bloomberg-terminal"
feel via the established Provider protocol.

Constraint that shaped the scope: providers are hermetic library code that must run
in headless cron, so they hit REST endpoints via `_common.http_get_json` and must NOT
depend on an interactive MCP session. And they must be fixture-first so CI never
touches the network.

## Decision

Ship the two providers whose `Fact` models already exist and can be built correctly
and tested end to end:

- **`news_sentiment`** -> `NewsItem` facts (headline, publisher, body/url, optional
  sentiment in [-1, 1]).
- **`analyst_actions`** -> `AnalystAction` facts (firm, normalized action, ratings,
  price targets).

Both follow the exact `alpaca_quotes` contract: fixture-replay first
(`fixtures/<TICKER>_*.json`); a live path via `http_get_json` against an
**env-configured** endpoint (`FINFORGE_NEWS_API_URL` / `FINFORGE_ANALYST_API_URL`) so
the same mapping works against whichever service is wired in (e.g. a self-hosted
financial hub) without hardcoding a vendor; fail-soft (missing config / dead call ->
`[]`, never abort a sweep); and a stable `observed_at` (published instant / action
day) so `content_hash` stays idempotent across daily re-pulls. Registered in
`providers/registry.py`, added to the import-linter independence contract, and pulled
per-ticker in `autopilot._ingest_evidence` alongside quotes/fundamentals/insider.

## Deliberately scoped as fast-follows (not shipped here)

`holdings_13f` (`HOLDING_13F`), `options_flow` (`OPTIONS_CHAIN`), and
`earnings_transcripts` (`TRANSCRIPT`) each need a NEW `Fact` model (only the
`FactKind` enum values exist today) AND a verified external API shape. Rather than
ship three speculative adapters against unverified payload shapes - exactly the
plausible-but-unverified code the repo's bar forbids - they are documented here as
identical-pattern follow-ups: add the `Fact` subtype in `core/models/facts.py`, then
a provider mirroring `news_sentiment` (fixture-first, env-configured live endpoint,
registry + import-linter + per-ticker ingest). No new architecture is required; only
the model + a fixture that pins the real shape once a source is chosen.

## Options considered

1. **Two complete, tested providers + documented pattern for the rest (selected).**
   Real, verifiable signal where the `Fact` models already exist; no speculative code.
2. **All five providers now as fixture-only stubs (rejected).** Three would need new
   models and guessed API shapes with live paths that raise `NotImplementedError` -
   surface without substance, and hard to trust.
3. **Wrap the financial-hub MCP directly (rejected).** MCP is an interactive/runtime
   concern; a cron provider must not depend on a session. The env-configured REST
   endpoint is the headless-safe equivalent.

## Consequences

- **Positive:** the judge/scorecard now have live news + analyst signal (fixture-first,
  cron-safe); the extension path for the remaining feeds is proven and one model +
  one fixture away; providers stay independent (import-linter green).
- **Negative:** the live endpoints are env-configured, so they emit nothing until a
  concrete news/analyst service URL is set (fail-soft by design); 13F/options/
  transcripts remain follow-ups.
- **Neutral:** facts flow through the same idempotent `write_fact` path and dedup on
  `content_hash`; adding them to the evidence pull is capped and fail-soft, so a dead
  feed never slows or breaks a cycle.

## References

- `providers/news_sentiment/`, `providers/analyst_actions/`; `providers/registry.py`;
  `pyproject.toml` (independence contract); `autopilot._ingest_evidence`.
- `core/models/facts.py` (`NewsItem`, `AnalystAction`); `_common.http_get_json`.
- ADR-0020 (observed_at idempotence), ADR-0016 (fundamentals/biotech provider
  pattern). Road-to-100% plan Phase 5.
