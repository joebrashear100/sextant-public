# 0031 — Point-in-time correctness: the `as_of` query layer, the `observed_at` discipline rule, and survivorship-safe universes

- **Status:** Accepted
- **Date:** 2026-07-03
- **Decider(s):** joe (owner)

## Context

Phase C of the fork's build-out plan (ADR-0030) identified point-in-time correctness as
the single biggest lever, and the thing that decides whether this project's capability
test is real or self-deception: any backtest-style claim over history is worthless if it
can see data before that data actually existed (look-ahead bias), if it silently drops
delisted or renamed tickers from historical universes (survivorship bias), or if a later
restatement leaks backward into an earlier point in time.

Investigation found the store was already halfway there. `Fact.observed_at` (the
timestamp a fact is *about*) was already a required, distinct field from `fetched_at`
(when it was fetched) — the right foundation. A partial query already existed
(`backtest/replay.py:replay_facts_at`, filtering `observed_at <= as_of`), but it fetched
up to 10,000 facts and filtered them in Python rather than pushing the filter to SQL, and
it lived in `backtest` rather than `store`'s public API. Grepping for "delist",
"survivorship", "restate", and "amend" across `store` and `providers` returned nothing —
survivorship handling did not exist at all.

## Decision

**Promote and fix the query.** New `finforge_store.queries.temporal.facts_as_of(store,
ticker, as_of, *, kind=None, limit=10_000)` pushes the filter to SQL against a new
compound index (`ticker, observed_at`), returns results in chronological order (the
correct order for feeding a scorer a fact stream "as it became known" — the old function
claimed this order but didn't actually deliver it, since it re-filtered
`find_facts_by_ticker`'s DESC-ordered output rather than using its own ASC query's
result order), and is exported from `store`'s public `__init__.py`.
`backtest.replay.replay_facts_at` becomes a thin wrapper so existing call sites are
unaffected.

**The restatement insight required no new schema, only a discipline rule.** Because
facts are immutable and idempotent on `content_hash`, a restated fundamental is naturally
a *new* fact — `facts_as_of` at a past cutoff correctly never sees it, *provided*
`observed_at` is always the specific document's own publication timestamp, never the
fiscal period it describes. This rule is now explicit and codified here.

**The audit that rule required turned up a real bug, not a hypothetical one.** Auditing
the four providers most likely to touch periodic/restatable data:

| Provider | Verdict | Finding |
|---|---|---|
| `fundamentals` | COMPLIANT | `observed_at` is the fetch/publication timestamp |
| `edgar_events` | COMPLIANT | `observed_at` is the actual SEC filing date (`filed_at`) |
| `finance_toolkit` | **VIOLATION** | `observed_at` is the fiscal period-end date (e.g. `2026-03-31T23:59:59` for "Q1 2026"), not the actual release date — real ratios publish weeks to months after period-end |
| `fred` | **VIOLATION** | `observed_at` is FRED's reference-period date, not its release date — real economic data (GDP, etc.) publishes weeks to months after the reference period; FRED's own ALFRED API extension exposes the correct `realtime_start` field but the provider doesn't use it |

Two of four providers currently leak future information into the past for any
point-in-time query. This is not fixed in this ADR — the fix touches provider-level
fetch logic and fixtures, which is Phase D's job (provider expansion), not Phase C's
(the query layer + the rule + the audit). It is tracked there explicitly so the finding
is not lost. Until fixed, `finance_toolkit` and `fred` facts should not be trusted in any
point-in-time replay.

**Survivorship is the genuinely new piece.** New table `securities_history` (ticker,
cik, `active_from`, `active_to`, `delisted_reason`, `renamed_to`) and a new query
`universe_as_of(store, as_of) -> list[str]`, so a historical universe scan reflects what
was actually tradeable then, not today's survivor set. Writers: `register_security`,
`close_security_period`.

## Options considered

1. **Extend `store` in place with a new `queries/temporal.py` module (selected).** The
   import-linter contract ("store does not import providers/scorer/agents") only
   restricts what `store` imports, not what extends it internally — no new package or
   cross-boundary dependency needed.
2. **A new top-level `dataplatform` package wrapping `store` (rejected).** Would add an
   extra layer and a new import edge for no benefit; the temporal concern is a query
   pattern over the same `facts` table, not a distinct subsystem.
3. **Fix the two provider violations inline, as part of this ADR (rejected, deferred to
   Phase D).** The fix requires sourcing real publication dates the current fixtures
   don't carry (a provider-level, fixture-level change), which is exactly Phase D's
   scope. Rushing it here risks an undertested data-correctness change; better tracked
   explicitly than done hastily.

## Consequences

- **Positive:** point-in-time queries are now SQL-pushed and part of `store`'s public
  API; a real, previously-invisible look-ahead bug is now documented with exact
  evidence instead of being an unknown risk; survivorship-safe historical universe
  queries are now possible, which they were not before at all.
- **Negative:** `finance_toolkit` and `fred` remain non-compliant until Phase D lands —
  anything built on top of point-in-time queries between now and then must exclude
  those two providers from any as-of-a-past-date claim.
- **Neutral:** `securities_history` is empty until something populates it (no provider
  currently calls `register_security`/`close_security_period`); populating it from a
  real delisting/ticker-change data source is itself a Phase D-adjacent task.

## Follow-ups

- Phase D: fix `finance_toolkit` and `fred` to use actual publication/release dates
  (FRED via its ALFRED `realtime_start` field) instead of period-end dates.
- Phase D-adjacent: a source and ingestion path for `securities_history` (delisting and
  ticker-change data) so `universe_as_of` has real data to query.
- As new compile-target routes (Phase E) or execution modeling (Phase F) consume
  historical data, they should use `facts_as_of`/`universe_as_of`, not raw
  `find_facts_by_ticker`.

## References

- `store/queries/temporal.py`, `store/writers/securities.py`, migration
  `0009_temporal.sql`, `backtest/replay.py` (now a thin wrapper).
- ADR-0030 (the fork rationale; names this as the top forward-direction priority).
