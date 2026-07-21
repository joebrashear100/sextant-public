# 0016 — Live fundamentals evidence + curated biotech catalyst calendar

- **Status:** Accepted
- **Date:** 2026-07-01
- **Decider(s):** tech-lead, portfolio-architect

## Context

Two gaps kept both asymmetric tracks from reaching autonomous deployability on
real evidence:

1. **No live floor evidence.** `derivation.structural_floor_pct` computes
   cash-per-share ÷ price from `FundamentalMetric` facts (names in
   `_CASH_METRICS` / `_SHARES_METRICS`) plus the latest `Quote`, but no live
   provider populated those facts — `finance_toolkit` is fixture-only. With no
   hard floor, Stage-3 disqualifier #1 (`dq1 = not floor_earned and p < 0.90`)
   killed candidates unless a judge overlay supplied the floor by assertion.
2. **No biotech feed.** Biotech is the one track with no free forward catalyst
   API: openFDA serves only historical data (FF-0029) and the ctgov sponsor
   resolver is blocked (FF-0144). Biotech only ever saw hand-seeded catalysts,
   while M&A/tender/spinoff/bankruptcy get market-wide EDGAR discovery.

Constraints: no new Python runtime dependency (yfinance is already declared with
a mypy override; the calendar uses stdlib `csv`), mypy `--strict`, coverage ≥85%,
CI hermetic (fixture mode never hits the network).

## Decision

Add two leaf providers. **`fundamentals`** (yfinance-backed, fixture-first) emits
`FundamentalMetric` facts named `cash` and `shares_outstanding` — exactly what
`structural_floor_pct` reads — plus a trailing `avg_dollar_volume`, so the
structural floor fires from hard balance-sheet data. **`biotech_events`** reads a
human-curated `config/biotech_catalysts.csv` (`ticker,drug,catalyst_type,
expected_date,notes`) via stdlib `csv.DictReader` and emits binary `Catalyst`
facts (`pdufa` / `fda_advcom` / `trial_readout`), wired one line into
`ingestion._source_plan` for `Track.BIOTECH`. The autopilot widen step ingests a
live quote + fundamentals per catalyst-universe ticker (capped, fail-soft) before
scoring.

## Options considered

1. **Curated CSV for biotech (selected).** Zero new dependency, stdlib `csv`
   (same pattern as the eight base-rate tables), and the file *is* the
   ticker↔drug↔date mapping — so it sidesteps the blocked ctgov resolver
   entirely. Cost: human-maintained, refreshed manually. Chosen: lowest friction
   under mypy `--strict` and honest about provenance (sources cited per-row).
2. **YAML calendar.** Rejected: PyYAML has no `types-PyYAML` stub configured, so
   `--strict` would need a new dev dep + override for no benefit over CSV.
3. **Unblock ctgov / scrape openFDA.** Rejected here: the sponsor resolver is a
   separate hard problem (FF-0144); a live FDA scraper is a follow-on ADR. The
   CSV makes biotech autonomous now without solving them.
4. **Judge supplies every floor.** Rejected as the *only* source: an LLM
   assertion is weaker evidence than a filed cash balance. Hard data should fire
   the floor when it exists; the judge fills in only where hard data can't.

## Floor authority (merge order)

`discovery_v2._derive_from_facts` resolves floor authority by construction:

1. Line 137 — `structural_floor_pct(facts)` computes the floor from hard
   `FundamentalMetric` + `Quote` facts. **This provider is what makes that
   non-None**; previously it was almost always `None`.
2. Lines 149–152 — when a hard floor is derivable it populates
   `structural_floor_pct` and `downside_to_floor_pct`.
3. Line 156 — `data.update(overlay[ticker])` merges the judge overlay on top.

By convention the judge estimates a floor **only when no hard floor exists**
(deal-price ÷ price for M&A; cash/share for biotech where financials are
missing). So in the common case there is no conflict: hard data present → judge
abstains on the floor → the hard floor stands; hard data absent → the judge
supplies it. The `data.update` order leaves the overlay as a deliberate escape
hatch for the rare case where an analyst must override a stale filed number
(e.g. cash burned since the last 10-Q).

## Consequences

- **Positive:** the biotech track is curated-autonomous (partially resolves
  FF-0144); the structural floor and liquidity picture can be earned from real
  data, not just judge assertion; no new runtime dependency.
- **Negative:** the biotech calendar is human-maintained and drifts — rows carry
  a `verify-date` note where only a quarter/half-year window is public;
  yfinance is unofficial and fragile, so the live fundamentals path is
  best-effort (fail-soft) and its values are *evidence inputs*, never a thesis.
- **Neutral:** the autopilot widen step now makes per-ticker network calls when
  `refresh=True`; bounded to 40 tickers/cycle (logged when capped) and skipped
  under fixture mode / `refresh=False`. Manual refresh cadence: the calendar is
  reviewed and re-seeded by hand (dated header), not on a schedule.

## Follow-ups

- Automated FDA PDUFA/AdCom scraper to replace manual curation (follow-on ADR).
- SEC Form 4 `InsiderTransaction` provider to earn criterion 9 on hard data.
- Unblock the ctgov sponsor resolver (FF-0144) for live trial-readout discovery.

## References

- Plan: `~/.claude/plans/yes-fix-everything-that-optimized-bumblebee.md`
  (Workstream C).
- `derivation.structural_floor_pct` (`_CASH_METRICS` / `_SHARES_METRICS`),
  `discovery_v2._derive_from_facts` (lines 137, 156), `seeds.py`.
- ADR-0004 (fixture-replay default), ADR-0011 (multi-track discovery),
  ADR-0012 (automated discovery). FF-0029, FF-0144.
