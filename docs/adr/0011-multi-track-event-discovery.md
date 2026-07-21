# 0011 — Multi-track asymmetric-event discovery (Track abstraction)

- **Status:** Accepted
- **Date:** 2026-06-30
- **Decider(s):** tech-lead, portfolio-architect, sr-architect, account owner

## Context

The v2.0 Asymmetric Trade Scorecard is **domain-agnostic** — `docs/migrated/scorecard.md`
lists biotech FDA, M&A arbitrage, court/antitrust, tender offers, spin-offs,
index inclusions, special-situations/bankruptcy, and non-FDA regulatory binaries
as valid domains. But the *discovery* and *derivation* plumbing was biotech-first
(hand-seeded biotech universe, FDA base rates, FDA tailwind keywords,
`TrialUpdate`-only primary evidence). The account owner asked to screen **all
seven tracks** automatically.

Exploration confirmed the engine (`score_asymmetric`), sizing (`plan_entry`), the
autotrade loop, the store schema, and the `Catalyst`/`AsymmetricInputs` models
are already generic. The biotech assumptions were isolated to five seams.

## Decision

Introduce a **`Track` abstraction** that parameterizes discovery/derivation
without touching the scoring engine:

- `core.enums.Track` + new `CatalystType` values; `orchestration/tracks.py`
  holds a frozen `TrackConfig` (catalyst types, tailwind keywords, prior loader,
  primary-evidence detector, alignment thresholds, judge prompt) and the
  `TRACK_CONFIGS` registry. **`Track.BIOTECH` reuses the exact original
  constants/functions**, so biotech behavior is byte-identical (a regression
  gate in CI).
- Per-track **cited starting-prior tables** (`*_base_rates.csv`), each marked
  EDITABLE and UNVALIDATED; posture is classified from the catalyst notes.
- Per-track **discovery connectors**, fixture-first, live where a free source
  exists:
  - **EDGAR full-text search** (`edgar_events`) is the shared spine for the four
    EDGAR-disclosed tracks (merger, tender, spin-off, bankruptcy).
  - **CourtListener** (`courtlistener`) for court/antitrust rulings.
  - **Best-effort scrapers** (`index_events`, `regulatory_events`) for index
    inclusions and non-FDA regulators, which have no free structured API — built
    fail-soft (a fetch error or layout change yields `[]`, never a crash) and
    documented as fragile.
- Per-track **LLM judge prompts**; the judge picks each ticker's prompt from its
  inferred track.
- `discover --track` / `autotrade --tracks` expose it; the concurrency rail stays
  global across tracks.

## Options considered

1. **Track registry parameterizing one engine (selected).** No engine fork; one
   code path; biotech stays identical; new tracks are data + a connector.
2. **A separate scorer per domain.** Rejected — duplicates the rubric and risks
   divergence from the single-source-of-truth scorecard.
3. **Biotech-only, leave the rest documented-blocked.** Rejected — the owner
   explicitly asked for all tracks, and the scorecard already generalizes.

## Consequences

- Positive: all seven tracks flow through the same audited engine; adding a track
  is a `TrackConfig` entry + a connector; biotech is provably unchanged.
- Negative: the **Stage-4 filters** (US-listed common stock, ADV ≥ $5M, no
  options) naturally reject cross-track candidates that aren't expressible as
  plain long stock — so merger-arb degrades to "long the target below deal
  price," spin-offs to "long the parent," and foreign/options-only plays are
  filtered out. This is correct, but it means some tracks yield few deployable
  candidates.
- Negative/honest: the scrapers are **fragile** (site redesigns break them;
  fail-soft + logged), the name→ticker and CIK→ticker resolvers are partial
  (unresolved hits skipped + logged), and the per-track priors are **unvalidated
  starting estimates** — real calibration still needs closed trades (FF-0072).
- Neutral: live discovery still needs network + (optionally) `COURTLISTENER_TOKEN`;
  CI exercises fixtures and mocked transport only.
