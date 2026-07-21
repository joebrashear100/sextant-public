<!-- Imported from joebrashear100/copilotfin:investments/scorecard.md (the declared
     single source of truth). Implemented by packages/scorer/asymmetric.py. -->

# Asymmetric Trade Scorecard
_Single source of truth for the 12-point asymmetric scorecard. All scoring across `positions.md`, `lessons-learned.md`, and external research prompts must use THIS rubric. If you find a different scoring system in another doc, update that doc to point here._

**Version:** 2.0 (May 6, 2026 — consolidated from earlier divergent versions in `positions.md` and prompt drafts)

---

## Domain (track-agnostic)

A candidate can come from any domain that produces a calendar-fixed event with binary or near-binary outcomes:
- Biotech FDA decisions (PDUFA, AdCom)
- M&A arbitrage (definitive merger close)
- Court rulings, antitrust decisions, tender offers
- Spin-off separations
- Index inclusions / reconstitutions
- Special situations, post-bankruptcy emergence
- Regulatory binaries outside FDA (FERC, FAA, NRC, EMA, MHLW)

Restricting to one domain (e.g. biotech-only) artificially narrows the funnel. The principles generalize.

---

## 12-Point Scorecard

A candidate must score **≥7/12 to deploy at half size**, **≥9/12 for full size**. Each line is binary unless graded; partial credit is not allowed on binary criteria.

| # | Criterion | Points | Notes |
|---|-----------|--------|-------|
| 1 | P(favorable resolution) ≥85% | 3 | Must have explicit basis (Phase 3 result, signed agreement, court precedent) |
|   | P(favorable resolution) 75–84% | 2 | |
|   | P(favorable resolution) 65–74% | 1 | |
|   | P(favorable resolution) <65% | 0 | |
| 2 | Structural downside floor covers ≥40% of price | 1 | Cash/share net of projected burn, hard NAV, multiple-compression to 10th-percentile of own 3yr history, hard asset value, tender price. **Synthetic substitutes do not count** (option spreads, "support levels", M&A speculation) |
| 3 | Mispricing source UNRELATED to catalyst asset | 1 | The reason the stock is cheap must be different from the reason the catalyst could fail. Macro selloff hitting a name with court date = PASS. Competitor approval threatening drug under FDA review = FAIL |
| 4 | Catalyst calendar-fixed within 90–180 days | 1 | "PDUFA Sept 18" qualifies; "sometime H2" does not. Outside window = 0 |
| 5 | Independent precedent | 1 | Comparable setup resolved favorably for a different name in same domain recently, AND mechanics apply here |
| 6 | Primary evidence | 1 | ≥1 hard, independently verifiable data point supports favorable outcome (Phase 3 readout, audited NAV, signed merger agreement, court precedent in same circuit) |
| 7 | Secondary evidence | 1 | A second independent data point pointing the same direction (insider buying with criterion 9, second Phase 3, board recommendation, regulatory pre-clearance, analyst-day guidance) |
| 8 | Institutional/regulatory tailwind | 1 | BTD, Priority Review, RTOR, fast-track, friendly antitrust posture, judge with relevant precedent, ETF eligibility confirmed, definitive agreement signed |
| 9 | Alignment signal | 1 | Meaningful insider buying in last 6 months (>$1M from named officer), OR ≥1 credible activist position, OR institutional ownership rising 2+ consecutive quarters. **Do not double-count with criterion 8** — analyst consensus alone is not enough; need distinct alignment vector |
| 10 | Kelly fraction ≥50% | 1 | Given P(success), upside-to-target, and downside-to-floor, optimal Kelly bet is ≥50% of bankroll. Show the math |

**Maximum: 12.** Score honestly — partial credit forbidden, when in doubt score 0.

---

## Stage 3 Disqualifiers

**Any one fires = automatic eliminate, regardless of total score.** These exist because EV math can be charitable; the disqualifiers prevent the model from talking itself into a structurally broken trade.

| # | Disqualifier | Why it fires |
|---|--------------|-------------|
| 1 | No structural floor (criterion 2 = 0) AND P(favorable) <90% | The downside must be bounded somehow — either by structure or by overwhelming probability. If neither, it's a coin-flip with unbounded loss |
| 2 | Mispricing source is causally connected to the catalyst asset | If the reason the stock dropped is the same reason the catalyst could fail, there is no mispricing — the market is correctly pricing the risk |
| 3 | Thesis rests on a single data point with no independent confirmation AND there is a documented prior failure on the same asset | RTF, prior CRL, prior court loss, terminated merger |
| 4 | Catalyst date undefined, conditional, or outside target window | The window is set by the search context (e.g. June 15 – Dec 31, 2026 for current screen) |
| 5 | Position size required to make the math work exceeds $2,000 at entry | Single-position cap = 25% of spec book |

---

## Stage 4 Operational Filters (added May 6, 2026)

These were missing from the original framework and surfaced from the VRDN miss / SRRK staleness lessons. Apply BEFORE scoring.

| # | Filter | Reason |
|---|--------|--------|
| 1 | **US-listed common stock or ADR only** | Robinhood retail account doesn't carry foreign-listed equities (Sweden, etc.) without sponsored ADRs. Sweden-listed names like Egetis, Hansa, Xspray are watchable but not deployable |
| 2 | **Average daily dollar volume ≥$5M** | Liquidity to enter and exit a $1,000–$2,000 position without market impact |
| 3 | **Earnings calendar tracked alongside binary catalyst** | Watchlist names with PDUFA in next 6 months get all quarterly earnings dates added to `catalysts.md`. Earnings calls move biotech stocks pre-PDUFA — missing them creates artificial entry delays (VRDN miss, May 5, 2026) |
| 4 | **No options, OTC pinks, premium-to-trust SPACs, leveraged ETFs** | Single-name common stock only |

---

## Sizing by Score

| Score | Sizing | Position |
|-------|--------|----------|
| 6/12 or below | NOT DEPLOYABLE | $0 |
| 7/12 | Half size | $1,000–1,200 |
| 8/12 | Three-quarters | $1,200–1,500 |
| 9/12 | Full size | $1,500–1,800 |
| 10/12 + | Aggressive (still capped at framework max) | $1,800–2,000 |

---

## Calibration Anchor

**A 7/12 with floor earned beats a 9/12 with floor at zero.**

The structural-floor criterion (#2) carries disproportionate weight in practical outcomes because:
- Variance kills before EV pays — single-trial outcomes are path-dependent
- P estimates are soft; floors are hard math
- Approval-day "sell the news" is documented; the floor is what's left when that happens

If a setup has a real cash floor, lower probability outcomes are still survivable. Without a floor, a high-probability bet that goes wrong can take ≥30% in a session.

---

## Pre-Committed Exit (Required Before Entry)

Document BEFORE buying — these are not in-the-moment decisions:

- **Favorable resolution** action (e.g. "sell 50–75% into spike same day, let remainder ride as commercial story")
- **Unfavorable resolution** action (e.g. "exit 100% next-day open, no averaging down, no waiting for appeal")
- **Thesis-invalidation triggers** between entry and catalyst (e.g. competitor approval in same indication, prior-CRL-style FDA action, executive departure)

If you can't write all three before clicking buy, the position isn't ready.

---

## What This Replaces

Earlier rubrics in this codebase used a simpler 6-criterion scoring (P, mispricing, BTD, Priority Review, Phase 3 count, Kelly). VRDN and SRRK were originally scored against that. Going forward, **all scoring uses the 12-point rubric in this document.** Historical scores in `positions.md` watchlist entries note their source rubric.
