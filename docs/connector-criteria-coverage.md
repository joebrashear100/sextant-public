# Connector → v2.0 scorecard criteria coverage

How each criterion of the v2.0 Asymmetric Trade Scorecard (`docs/migrated/scorecard.md`,
implemented in `packages/scorer/asymmetric.py`) can be fed from live data, and which
source supplies it. Maintained as a map for whoever wires the live ingestion behind
`discover --rubric v2`.

## Key finding

The **built-in finforge providers are quote-only in live mode** — `FinnhubProvider.fetch()`
returns a single `Quote`; `sec`, `ctgov`, `openfda`, etc. are fixture-replay only. The rich
scoring inputs come instead from the **session MCP connectors** (Alpaca, Robinhood,
Financial Hub / Finnhub, ClinicalTrials.gov, FRED). A name scored on built-in providers alone
gets a quote and nothing else — which is why an honest v2.0 screen needs the connector bridge.

## Coverage map

| # | Criterion | Type | Live source | Status |
|---|-----------|------|-------------|--------|
| 1 | P(favorable) 0–3 | judgment | FDA base-rate CSV + ClinicalTrials phase/indication; explicit basis required | partial — defaults to 0 without a basis |
| 2 | Structural floor ≥40% | judgment | cash/share (Financial Hub financials) vs price (Alpaca) | derivable; not yet wired |
| 3 | Mispricing unrelated | judgment | news/price-history context | analyst overlay |
| 4 | Catalyst calendar-fixed 90–180d | mechanical | ClinicalTrials.gov readout / PDUFA date | **wired** (`discovery_v2`) |
| 5 | Independent precedent | judgment | research | analyst overlay |
| 6 | Primary evidence | mechanical-ish | a `TrialUpdate` with primary endpoint met | **wired** (partial) |
| 7 | Secondary evidence | judgment | second independent data point | analyst overlay |
| 8 | Institutional/regulatory tailwind | judgment | BTD / Priority Review / RTOR (OpenFDA, news) | derivable; not yet wired |
| 9 | Alignment signal (>$1M insider buy / 6mo) | mechanical | Financial Hub / Finnhub insider transactions | **wired** (`discovery_v2`) |
| 10 | Kelly fraction ≥50% | mechanical | needs P + upside-to-target + downside-to-floor | analyst overlay (FF-0143) |

### Stage-4 operational pre-filters

| Filter | Live source | Status |
|--------|-------------|--------|
| US-listed common/ADR | Robinhood / Alpaca asset metadata | defaulted True; not yet enforced from data |
| **ADV ≥ $5M** | Alpaca / Robinhood: price × avg volume | **wired** (`discovery_v2`) |
| Earnings calendar tracked | Robinhood `get_earnings_calendar` | operational, advisory |
| No options/OTC/SPAC/leveraged ETF | asset metadata | defaulted True |

## Connector notes (as of 2026-06-30)

- **Alpaca** — live: `get_stock_snapshot` (OHLCV, volume, bid/ask), `get_news`. Paper trading account also attached.
- **Robinhood** — live: `get_equity_fundamentals` (P/E, P/B, float, mktcap, 52-wk, avg volume), `get_earnings_calendar`. Symbol set can lag (some tickers `not_found`).
- **Financial Hub / Finnhub** — live: `get_insider_transactions`, `get_financial_summary` (cash/debt/etc.), `get_company_overview`, filings. Requires `FINNHUB_API_KEY`.
- **ClinicalTrials.gov** — live, no auth: trial search + details (catalyst calendar).
- **FRED** — `FRED_API_KEY` set; 10y/VIX etc. for macro.
- **Bigdata.com** — subscription paused; unavailable.

No single connector is complete; they're redundant (e.g. Robinhood missing a ticker is covered by
Alpaca + Financial Hub). Resolve tickers carefully — a fat-fingered symbol (ATXX vs **ATXS**)
silently returns empty rather than erroring.
