# 0020 — Index-announcement scraper fixes + Alpaca quote provider

- **Status:** Accepted
- **Date:** 2026-07-02
- **Decider(s):** tech-lead, portfolio-architect

## Context

Two provider-layer problems surfaced in a live run:

1. **The index-inclusion catalyst track was silently degrading.** `index_events`
   scrapes three public index-announcement listings (S&P DJI, MSCI, FTSE Russell).
   Live: MSCI returned 200 (fine), but **FTSE Russell 404'd** (the site moved from
   `ftserussell.com` to LSEG) and **S&P DJI 403'd** (an Akamai bot-wall). Two of
   the three catalyst sources yielded nothing, so index-inclusion candidates went
   undiscovered — fail-soft by design, but quietly wrong.
2. **The autopilot quote came from yfinance.** `autopilot._ingest_evidence` pulls
   a per-ticker `Quote` (price + volume) so `derivation.structural_floor_pct`
   (cash/share ÷ price) and the Stage-4 liquidity picture can be earned from hard
   data. That quote came from `YFinanceProvider` — an unofficial, rate-limited,
   frequently-throttled endpoint — the least reliable input on the hot path to a
   go-live gate.

Constraints (identical to ADR-0016 / ADR-0018): no new Python runtime dependency,
mypy `--strict`, coverage ≥85%, CI hermetic (fixture mode never hits the network),
import-linter "providers do not import each other".

## Decision

### FIX 1 — index scrapers

- **FTSE Russell URL updated.** `ftserussell.com/index-announcements` now 301s to a
  dead `lseg.com/.../indices-announcements` (404). The live index-notices listing
  is `https://www.lseg.com/en/ftse-russell/index-resources/notices` (verified
  **200**, no redirect — the FTSE Russell "Index Notices" directory that links to
  per-family change notices). The source URL is updated in lockstep with a shipped
  fixture so the `ftse_russell` branch is exercised in tests.
- **S&P DJI gets realistic browser headers — but remains blocked.** `sp_dji` now
  sends a desktop-Chrome `User-Agent` + `Accept` / `Accept-Language` headers
  (per-source headers via `_source_headers`; `msci` and `ftse_russell` keep the
  plain `finforge/0.1` UA since they serve a plain GET fine). This is the correct
  best-effort, **but it does not work**: S&P still returns **403** to every variant
  tried (plain UA, full browser UA, `Sec-Fetch-*` headers, alternate host) because
  the block is a JavaScript/cookie challenge a plain HTTP GET cannot satisfy. Per
  the explicit instruction, this is **not** claimed as fixed — the source stays
  fail-soft (a live 403 is logged, yields `[]`, never aborts the sweep) and is
  recorded here as still-blocked. Getting past it would require a headless browser
  (out of scope; see Follow-ups).

Fail-soft is preserved throughout: a dead source logs `index_fetch_failed` and
yields 0; one malformed entry is skipped, never fatal.

### FIX 2 — Alpaca quote provider

Add a leaf provider **`alpaca_quotes`** that reads Alpaca's market-data **snapshot**
endpoint (`GET /v2/stocks/{symbol}/snapshot?feed=iex`) and emits one `Quote` per
ticker from `latestTrade.p` (price) and `dailyBar.v` (volume). `autopilot._ingest_
evidence` swaps its quote source from `YFinanceProvider` to `AlpacaQuotesProvider`
— **quotes only**; `FundamentalsProvider` (yfinance) still supplies fundamentals
and `InsiderTransactionsProvider` still supplies insider buys. `YFinanceProvider`
is left in place for its other callers (`graphs/poc.py`, `graphs/mvp.py`).

## Options considered

1. **Alpaca snapshot for quotes (selected).** Alpaca is already paid for — the
   in-repo paper broker (`alpaca_read`) uses the same keys and the same
   `data.alpaca.markets/v2/stocks/...` shape. The IEX feed is more than adequate
   for a once-a-cycle, low-frequency evidence read. Chosen: strictly more reliable
   than yfinance at zero marginal cost and no new dependency.
2. **Keep yfinance, add retries/caching.** Rejected: it papers over an unofficial,
   throttled endpoint on the hot path to the go-live gate when a paid, reliable
   source is already wired up for reconciliation.
3. **A different paid quote vendor (Finnhub, Polygon, …).** Rejected: adds a key /
   cost / dependency for data Alpaca already serves us.

For the index scrapers, the alternative to updating the URL + trying browser
headers was to drop the blocked sources entirely; rejected because FTSE now works
with a one-line URL change and S&P may become reachable later via a headless
browser — keeping them fail-soft costs nothing and preserves the catalyst track.

## Why duplicate the Alpaca data-API client instead of importing `alpaca_read`

The data host (`data.alpaca.markets`), the `/v2/stocks/{symbol}/snapshot` shape,
and the `APCA-API-KEY-ID` / `APCA-API-SECRET-KEY` auth are **duplicated** into
`alpaca_quotes/client.py` rather than imported from
`finforge_orchestration.brokers.alpaca_read`. The import-linter contract "providers
do not import each other" (ADR-0001) and the broader provider-independence
principle forbid a provider reaching **up** into `finforge_orchestration`: a
provider must be an independent leaf below the orchestration layer. The duplicated
surface is a handful of lines, kept consistent with `alpaca_read` so both read the
same feed; the contract independence is worth the small duplication. The provider
is added to the independence contract's module list.

## observed_at idempotence (the load-bearing choice)

`content_hash` includes `observed_at` and **excludes** `fetched_at`, so re-fetching
the same upstream record must produce an identical hash for the store to dedup it.

The snapshot's `latestTrade.t` is an RFC-3339 timestamp with **nanosecond**
precision that moves on **every trade** (verified against a real live snapshot:
`2026-07-02T20:08:05.786110004Z`). Stamping `observed_at` from it whole — or from
`utcnow()` — would change the hash on every re-fetch and re-insert the same quote
each cron cycle, bloating the store without bound. `observed_at` is therefore the
**trade day** (`latestTrade.t` truncated to midnight UTC via the first 10 chars):
one `Quote` per ticker per trading day, so a daily re-ingest dedups. A missing or
unparseable timestamp falls back to today's UTC date so the fact still validates
(fail-soft). A test proves two fetches with different `fetched_at` yield the same
`content_hash`. This is the exact same `observed_at`-idempotence fix just applied
to the `insider_transactions` provider (ADR-0018) — the two providers now share
the convention: stamp `observed_at` from a **stable** upstream value, never `now()`.

`price` is built via `Decimal(str(latestTrade["p"]))` so the `Quote.price: Decimal`
field carries no binary-float noise, matching the yfinance provider.

## Consequences

- **Positive:** the hot-path quote is now a paid, reliable IEX feed instead of an
  unofficial throttled one; the FTSE index-inclusion source works again; no new
  runtime dependency; the provider is an independent leaf (import-linter kept) and
  hermetic in CI (fixture mode; the AAPL fixture is recorded from a real live
  snapshot so the trade-day parser runs against a real nanosecond timestamp).
- **Positive:** trade-day `observed_at` makes quote re-ingestion idempotent — no
  per-cron store bloat.
- **Negative / honest:** **S&P DJI remains blocked (403).** The realistic browser
  headers do not defeat the JS challenge; that source contributes no catalysts
  until a headless-browser path exists. This is documented, not hidden.
- **Neutral:** `alpaca_quotes` makes one snapshot GET per universe ticker on the
  live path; the autopilot widen step is already capped (40 tickers/cycle) and
  fail-soft, and Alpaca's paid rate limits are ample for that volume.

## Follow-ups

- A headless-browser fetch path (or a licensed S&P DJI data feed) to unblock the
  `sp_dji` index-announcement source.
- Consider retiring the yfinance quote path entirely once `alpaca_quotes` has
  soaked, and factoring the shared Alpaca data-API surface into a place that sits
  *below* providers (like `http_get_json`) without breaking independence.
- Volume currently comes from `dailyBar.v` (whole-session). If intraday liquidity
  granularity is ever needed, `minuteBar.v` is in the same snapshot.

## References

- `autopilot._ingest_evidence` (per-ticker widen: quote + fundamentals + insider).
- `finforge_core.models.facts.Quote` (`price: Decimal`, `volume: int | None`),
  `_FactBase.content_hash` (excludes `fetched_at`).
- `finforge_orchestration.brokers.alpaca_read` (`DATA_BASE_URL`, `/v2/stocks/...`
  shape — the duplicated reference).
- `finforge_providers.index_events.client` (`_SOURCES`, `_source_headers`).
- ADR-0001 (provider independence), ADR-0004 (fixture-replay default),
  ADR-0016 (live fundamentals — the yfinance-backed quote this partly supersedes),
  ADR-0018 (insider Form 4 provider — same `observed_at`-idempotence fix).
- Recorded fixture provenance: AAPL live IEX snapshot 2026-07-02
  (`packages/providers/src/finforge_providers/alpaca_quotes/fixtures/`).
