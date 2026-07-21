# 0033 — Bloomberg-terminal-grade provider expansion: options chain, 13F, transcripts, and a rolling-ADV capacity signal

- **Status:** Accepted
- **Date:** 2026-07-04
- **Decider(s):** joe (owner)

## Context

ADR-0030's Phase D scope named five concrete data-breadth gaps against the "dream spec"
goal: a real options surface (today's `tradier` only emits an `iv_percentile` summary),
13F institutional holdings (the `HOLDING_13F` `FactKind` existed with no model or
provider), earnings transcripts (same situation for `TRANSCRIPT`), economic-indicator
classification (`ECONOMIC_INDICATOR` existed unused; `fred` emits `FundamentalMetric`
instead), and market-microstructure depth (no Level 2/order-book source at all).

ADR-0031 separately left one explicit, load-bearing follow-up for this phase: two
providers (`finance_toolkit`, `fred`) were found stamping `observed_at` as a fiscal
period's end date instead of the fact's true publication instant — a real look-ahead bug,
not a hypothetical one. Before adding new data breadth on top of the point-in-time
foundation, that foundation's own confirmed defects needed to be either fixed or verified
already fixed.

## Decision

### 0. Verified ADR-0031's carried-over defect was already closed

Both fixes had already landed and shipped to `origin/main` earlier in the same build-out
(`9b6d6c5` — FRED now uses `realtime_start`; `c99a982` — `finance_toolkit` now requires
`source_filed_at`), ahead of this phase's own work. Re-read both provider clients in full
to confirm live: `fred/client.py` raises `ValueError` on a payload missing
`realtime_start` rather than silently falling back to the reference-period `date`;
`finance_toolkit/client.py` does the same for `source_filed_at`. No further action was
needed here — recorded so the ADR-0031 follow-up is explicitly closed, not silently
dropped.

### 1. Options surface — extend `tradier`, don't add a parallel provider

`tradier`'s own docstring already declared intent to grow into a full chain ("Full
options-chain expansion... deferred to Phase 3"), so the extension lives there rather than
as a new `polygon`/`databento`-style provider — one options data source per underlying
concept, not two competing ones. `fetch()` now returns
`list[FundamentalMetric | OptionsChain]`: the existing `iv_percentile` summary plus one
new `OptionsChain` fact per contract (strike, expiration, bid/ask/last, volume, OI, all
five standard greeks) sourced from a new `options_chain` fixture endpoint alongside the
existing `options_summary` one.

**`observed_at` discipline for this fact kind is different from a periodic report.** A
chain snapshot is continuous market data with no publication lag to model — `observed_at`
is simply the capture instant, the same posture as `alpaca_quotes`/`Quote`. This is why
`FactKind.OPTIONS_CHAIN` is correctly exempt from the Phase H audit's
`period_end_lookahead` check, which only ever scopes to periodic-report kinds
(`FUNDAMENTAL_METRIC`) — documented explicitly in the module docstring so a future reader
doesn't mistake the exemption for an oversight.

**A stale ticket reference was caught and corrected in passing.** The pre-existing
docstring cited `FF-0033` as the tracking ticket for this expansion; `docs/backlog.md`
shows `FF-0033` was long since reassigned to an unrelated scorer criterion
(`criterion_01_p_favorable`). No live backlog item ever tracked the options-chain
expansion specifically. The docstring now says so directly instead of perpetuating a
false cross-reference — caught by checking the claim before restating it, the same
discipline the Phase H semantic audit exists to apply automatically.

### 2. Two new providers, following the established 11-step checklist exactly

**`holdings_13f`** — new `Holding13F` fact model (`filer_cik`, `filer_name`,
`shares_held`, `value_usd`, `pct_of_portfolio`, `period_end`, `is_new_position`,
`is_closed_position`) and `Holdings13FProvider`. `observed_at` discipline mirrors
`finance_toolkit`'s fix exactly: a 13F-HR's holdings become knowable when the filing was
**filed** (due within 45 days of quarter-end), never on `period_end` itself. The fixture
must carry each filer's own `filed_at`; a payload without it raises `ValueError` rather
than falling back to a period-derived guess. Live cross-filer CUSIP aggregation is
honestly deferred (needs a verified CUSIP-to-ticker source this POC doesn't have).

**`earnings_transcripts`** — new `Transcript` fact model (`event_type`, `period`,
`speaker_role`, `speaker_name`, `segment`, `text`, `sentiment_score`) and
`EarningsTranscriptsProvider`, one fact per speaker segment. Unlike the two providers
above, a transcript segment's own publication instant is a real, directly-known
timestamp — the call happened at a specific time and is normally transcribed same-day —
so there is no period-end proxy to guard against here; the fixture's `event_at` is used
directly. Live integration is honestly deferred (paid vendors; scraping is fragile and
ToS-risky across issuers with no consistent format).

Both register in `registry.py` and the "providers do not import each other"
import-linter contract, following the exact pattern of every existing provider. 17 new
tests between the two (8 for `holdings_13f`, 9 for `earnings_transcripts`), covering
protocol compliance, fixture-mode round-trips, the malformed-payload `ValueError` paths,
and (for 13F) the new/closed-position flags.

### 3. `ECONOMIC_INDICATOR` model added; `fred`'s kind migration deliberately deferred

Added the `EconomicIndicator` fact model (`series_id`, `value`, `period`,
`revision_number`) to close the "model exists, `FactKind` doesn't" gap named in ADR-0030.
**Did not** migrate `fred`'s emitted kind from `FUNDAMENTAL_METRIC` to
`ECONOMIC_INDICATOR` — the plan's own language flagged this as "worth reconciling," not
required, and two real consumers would silently break on that migration:

- `finforge_regime/tag.py`'s `_latest_metric` hardcodes `kind = 'fundamental_metric'` in
  raw SQL.
- `finforge_scorer/criterion_07_macro_alignment.py` does an `isinstance(fact,
  FundamentalMetric)` check.

Both would need updating in lockstep with the migration, and FRED's restatement/revision
handling is already correctly solved by `observed_at`/`realtime_start` (point-in-time
correctness does not depend on which `FactKind` label is attached). Forcing the migration
now trades a real regression risk for a taxonomy purity gain with no functional payoff.
`EconomicIndicator` exists and is ready for a future provider that has no legacy
`FundamentalMetric` consumers to break.

### 4. A new, genuinely additive rolling-ADV capacity signal

Confirmed via grep before writing anything that "no ADV computation exists anywhere" was
not quite true: `discovery_v2.py` computes a single-snapshot `price * latest.volume`
approximation, `criterion_09_liquidity.py`/`asymmetric.py` enforce a `$5M` flat
dollar-volume scorer gate, and `fundamentals`'s client passes through an external ADV
figure. None of these is a real *rolling* average computed from the store's own `Quote`
history, point-in-time-fair. That is what this adds:

- `finforge_portfolio.capacity.compute_rolling_adv` — pure (no store import, matching
  every other module in `portfolio`), takes a `Sequence[Quote]` window the caller has
  already filtered, returns a `CapacityTag`. A quote with no volume figure is excluded
  from the average, never treated as a `$0` data point — a fabricated zero would misread
  as "provably illiquid" instead of "no data."
- `finforge_orchestration.capacity_tagging.tag_universe_capacity` — the store-aware
  wiring: `universe_as_of` for the survivorship-safe ticker list, `facts_as_of` for each
  ticker's point-in-time-fair quote history, sliced to the trailing `window_days` before
  handing to the pure function above.
- `finforge_views.capacity.render_capacity` and `finforge cli view capacity` — read-only
  markdown output, explicitly labeled "Observational only" in its own output.

**A real gotcha caught before it became a bug:** `facts_as_of`'s SQL is
`ORDER BY observed_at ASC LIMIT ?` — chronological from the *beginning* of history, not a
trailing window. A naive rolling-window implementation that passed a small `limit` to
narrow the query would have silently returned a ticker's *oldest* N quotes instead of its
most recent N, producing stale ADV figures that would look plausible without being
checked against the actual SQL. Fixed by fetching the full point-in-time-fair history
(no restrictive limit) and taking the trailing slice in Python at the orchestration
layer, keeping `portfolio.capacity` itself pure and store-agnostic.

**This is observational only.** Nothing here gates discovery, scoring, or placement.
`Hypothesis.min_adv_usd` remains the documented, unenforced placeholder it already was
(`hypothesis_runtime.py`); this module exists so a real point-in-time-fair capacity
number is available if a future decision wires it into that gate or into Phase F's
execution-realism ADV-based capacity ceiling.

## Options considered

1. **New standalone options-chain provider (rejected).** `tradier` already declared this
   intent in its own docstring; a second provider would fragment one data concept across
   two sources for no benefit.
2. **Force the `fred` kind migration now, fixing the two downstream consumers in the same
   commit (rejected, deferred).** Technically straightforward, but expands this ADR's
   blast radius into `regime` and `scorer` for a purely cosmetic/taxonomy win — exactly
   the kind of unrelated-file scope creep the project's own change-discipline rules
   against. Better done later as its own small, explicit ADR if the payoff is ever real
   (e.g. a second `ECONOMIC_INDICATOR`-native provider that needs the distinction).
3. **Build the microstructure/Level-2 provider now, completing Phase D's full original
   list (rejected, deferred to Phase F).** The plan itself scopes microstructure data as
   feeding Phase F's execution-impact model specifically. Building it now, ahead of that
   model's concrete field requirements, risks guessing the wrong shape and redoing it;
   better built alongside the consumer that actually needs it.
4. **Restrict `compute_rolling_adv` to a fixed window baked into the pure function
   (rejected).** Would leak a store/orchestration-layer concern (the caller's choice of
   window and its as-of cutoff) into the one package required to stay store-agnostic;
   `window_days` is a parameter precisely so the pure function has no opinion on it.

## Consequences

- **Positive:** the options surface, 13F, and transcript gaps named in ADR-0030 are
  closed with real fixture-backed providers; a genuine rolling capacity signal exists
  for the first time; a stale ticket cross-reference and two stale provider-count claims
  (`docs/architecture.md`) were caught and fixed rather than left to the nightly semantic
  audit to find later.
- **Negative:** `fred` facts remain classified as `FUNDAMENTAL_METRIC` — any future code
  that filters facts by `FactKind.ECONOMIC_INDICATOR` will not see FRED data until the
  deferred migration happens. Microstructure/Level-2 depth remains entirely absent.
- **Neutral:** the new `capacity` view and `CapacityTag` model have no consumers yet
  beyond the CLI view itself — by design, since wiring it into an actual gate is an
  explicitly separate, not-yet-approved future decision.

## Follow-ups

- Phase F: build the microstructure/Level-2 provider once the execution-impact model's
  field requirements are concrete, and use `compute_rolling_adv`'s output for the
  ADV-based capacity ceiling named in ADR-0030's Phase F scope.
- If a future provider is genuinely `ECONOMIC_INDICATOR`-native (not FRED), reconsider
  the `fred` kind migration at that point with `regime/tag.py` and
  `criterion_07_macro_alignment.py` updated in the same change.
- Phase E's options-positioning-gated route (the first new compile-target family) is the
  first real consumer of the new `OptionsChain` fact — this ADR only adds the data, not
  the gate that reads it.

## References

- `packages/providers/src/finforge_providers/tradier/client.py`,
  `packages/providers/src/finforge_providers/holdings_13f/`,
  `packages/providers/src/finforge_providers/earnings_transcripts/`
- `packages/core/src/finforge_core/models/facts.py` (`OptionsChain`, `Holding13F`,
  `Transcript`, `EconomicIndicator`)
- `packages/portfolio/src/finforge_portfolio/capacity.py`,
  `packages/orchestration/src/finforge_orchestration/capacity_tagging.py`,
  `packages/views/src/finforge_views/capacity.py`
- ADR-0030 (names all five Phase D gaps), ADR-0031 (the `observed_at` discipline rule
  and the two look-ahead bugs this ADR confirms are already fixed)
