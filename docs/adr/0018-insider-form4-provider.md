# 0018 — SEC Form 4 insider-transaction provider (criterion 9 live feed)

- **Status:** Accepted
- **Date:** 2026-07-02
- **Decider(s):** tech-lead, portfolio-architect

## Context

Scorecard criterion 9 (management alignment) had **no live feed**. Nothing in the
platform ingested `InsiderTransaction` facts, so
`discovery_v2._derive_from_facts` (which sets
`has_alignment_signal = insider_buy_usd >= cfg.alignment_buy_usd`, summing
`price_per_share * shares` over recent `transaction_type == "buy"` facts) could
only ever earn criterion 9 from an LLM-judge assertion. Every other track already
draws on hard connector data; alignment was the last criterion running on
judgment alone. ADR-0016 explicitly listed this provider as a follow-up ("SEC
Form 4 `InsiderTransaction` provider to earn criterion 9 on hard data").

Constraints (identical to ADR-0016): no new Python runtime dependency, mypy
`--strict`, coverage ≥85%, CI hermetic (fixture mode never hits the network),
import-linter "providers do not import each other".

## Decision

Add a leaf provider **`insider_transactions`** that reads SEC **Form 4** ownership
filings — the free, authoritative record of insider open-market activity — and
emits `InsiderTransaction` facts.

`fetch(ticker)` resolves the issuer CIK (`company_tickers.json`), pulls the
submissions JSON, selects recent `form == "4"` filings (last 180 days by filing
date, capped at 30 to bound cost), downloads each filing's primary **ownership
XML**, and parses every `nonDerivativeTransaction` into an `InsiderTransaction`.
Source is `insider_transactions:sec_form4`; `fetched_at` is `utcnow()` while
`observed_at` is stamped from the trade date (see Consequences); the same date is
preserved in `transaction_date`.

The autopilot widen step (`autopilot._ingest_evidence`) now pulls insider Form 4s
per catalyst-universe ticker alongside the live quote + fundamentals (capped,
fail-soft), so criterion 9 lights up automatically at score time.

### Transaction-code mapping

Form 4 `transactionCoding/transactionCode` maps to `transaction_type`:

| Code | Meaning | Mapped type |
|------|---------|-------------|
| `P`  | Open-market / private **purchase** | `buy` |
| `S`  | Open-market / private **sale** | `sell` |
| `A`  | **Grant / award** (comp) | `grant` |
| `M`  | **Exercise** of a derivative | `exercise` |

Every other code — `F` (tax withholding), `G` (gift), `C` (conversion), … — is
**skipped**. Only `P` (buy) drives criterion 9; the other three are captured for
completeness / future signals but do not count toward alignment. `nonDerivative
Holding` rows (position snapshots with no transaction) are ignored.

## Options considered

1. **SEC Form 4 XML, fixture-first (selected).** The filings are free, complete,
   and authoritative — the primary regulatory record of insider trades. Parsed
   with stdlib `xml.etree.ElementTree` (no new dependency), fixture-replay-first
   exactly like `edgar_events` so CI stays hermetic. Chosen: lowest friction
   under the constraints and the strongest possible provenance.
2. **A paid/aggregated insider API (Finnhub insider-transactions, Quiver, etc.).**
   Rejected: adds a key + cost + a runtime dependency for data that is a thin
   derivative of the Form 4s we can read directly for free.
3. **Judge supplies the alignment signal.** Rejected as the *only* source: an LLM
   assertion about "insiders are buying" is far weaker evidence than a filed,
   dated, signed Form 4 with share counts and prices. Hard data should fire the
   signal when it exists; the judge remains the fallback where it does not.

## Why duplicate the SEC helpers instead of importing `edgar_events`

The CIK resolver, the SEC URL constants, the `SEC_USER_AGENT` header, and the
`_DEFAULT_UA` string are **duplicated** into `insider_transactions/client.py`
rather than imported from `edgar_events`. The import-linter contract "providers
do not import each other" (ADR-0001, `[[tool.importlinter.contracts]]`
`independence`) forbids a provider→provider import: each provider must be an
independent leaf so one connector's failure or refactor cannot ripple into
another. The duplicated helpers are a handful of lines and are kept
byte-identical to `edgar_events` so both resolve CIKs the same way; the contract
independence is worth the small duplication. (A shared SEC helper would properly
live in `finforge_providers._common` or `finforge_core`, but that is a larger
refactor deliberately deferred — see Follow-ups.)

## Security note (XML parsing)

`xml.etree.ElementTree` is on bandit's blacklist (B313/B314/B405) for untrusted
XML. `defusedxml` is not a dependency and adding one is out of scope, so the
provider parses through `_safe_fromstring`, which **rejects any `DOCTYPE`/`ENTITY`
declaration** before handing the document to ElementTree. That structurally
prevents both external-entity (XXE) and internal-entity ("billion laughs")
expansion — the concrete mitigation the blacklist warns about — using stdlib
only. Real Form 4 ownership documents are plain, DTD-less XML (verified against
live EDGAR filings), so the guard never rejects a legitimate filing. Bandit
passes clean at both the CI (`-ll`) and pre-commit (all-severity) invocations.

## Consequences

- **Positive:** criterion 9 (management alignment) is earned from hard, filed
  insider-buy data instead of an LLM assertion; no new runtime dependency; the
  connector is independent (import-linter kept) and hermetic in CI (fixture
  mode).
- **Negative:** Form 4 fan-out — heavy filers (large banks, index funds) file
  hundreds of Form 4s. The per-ticker window (180 days) and cap (30 filings)
  bound the cost, and the autopilot widen step is already capped at 40
  tickers/cycle and fail-soft, but a full sweep still makes one document GET per
  recent filing. A politeness delay respects SEC fair-use.
- **Positive:** `observed_at` is stamped from the trade date, not `utcnow()`.
  `content_hash` includes `observed_at` but excludes `fetched_at`, so a `utcnow()`
  stamp would change the hash every cron cycle, re-inserting the same buy and
  inflating criterion 9's summed `insider_buy_usd` linearly over time. The stable
  trade date makes re-ingestion idempotent and lets `derivation`'s alignment
  window (which cuts on `observed_at`) filter by real trade recency. (The biotech
  calendar provider stamps `utcnow()` and carries the same latent duplication;
  lower impact there since discovery keys on the nearest catalyst rather than a
  sum, but tracked as a follow-up.)

## Follow-ups

- Factor the shared SEC access helpers (CIK resolver, UA, URL constants) into
  `finforge_providers._common` so `edgar_events`, `sec`, and
  `insider_transactions` stop duplicating them — without breaking the provider
  independence contract (the shared code sits *below* providers, like
  `http_get_json`).
- Consider a cross-issuer discovery path (Form 4 full-text / daily index) to
  surface market-wide insider-buying clusters, mirroring `edgar_events.discover`.

## References

- `discovery_v2._derive_from_facts` (`insider_buy_usd`, `has_alignment_signal`),
  `tracks.py` (`alignment_buy_usd`, `alignment_window_days`).
- `autopilot._ingest_evidence` (per-ticker widen: quote + fundamentals +
  insider Form 4s).
- `finforge_core.models.facts.InsiderTransaction`.
- ADR-0001 (provider independence), ADR-0004 (fixture-replay default),
  ADR-0016 (live fundamentals + biotech calendar — named this as a follow-up).
- Recorded fixture provenance: OXY, Richard A. Jackson (President & CEO), Form 4
  code-P open-market buy, filed 2026-06-24
  (`packages/providers/src/finforge_providers/insider_transactions/fixtures/`).
