# 0036 — Factor/risk-premia sleeve: a continuous tilt, verified outside the hypothesis pipeline

- **Status:** Accepted
- **Date:** 2026-07-04
- **Decider(s):** joe (owner)

## Context

ADR-0030's Phase G was added after an explicit edge-category review (capacity-constrained,
factor/risk premia, event-driven/catalyst, behavioral). Event-driven is what the rest of
this system already does, and Phases D/E deepen it further; behavioral discipline is
already mostly captured by the seven-gate architecture; capacity-constraint is a
precondition already folded into Phase D/F, not a new strategic direction. Factor/risk
premia (value, momentum, quality, size) was the one genuinely new direction — a
documented, persistent premium whose edge is behavioral discipline through multi-year
drawdowns, not secrecy.

It does not fit the existing `Hypothesis` → compile → discover → place → BH-FDR-confirm
pipeline: that machinery grades discrete, resolvable bets (a catalyst either resolves
favorably or it doesn't). A factor tilt is a continuous portfolio weighting held across
many rebalances with no single resolution date — its verification question is "does a
long-horizon Sharpe ratio and t-stat on the tilt basket beat an equal-weight benchmark,"
not "did this specific bet clear its bar." Forcing it into the hypothesis shape (e.g. one
`Hypothesis` per rebalance) would fabricate a resolution event that doesn't exist.

Two real data facts, verified rather than assumed, grounded scope before writing code:

- `finforge_core.enums.FactKind` has no factor-specific value, and none was needed — the
  four factors compute entirely from data already flowing through the system.
- The `fundamentals` provider (`packages/providers/src/finforge_providers/fundamentals/`),
  the one `autopilot.py` actually calls, already pulls `yf.Ticker(...).info` for `cash`/
  `sharesOutstanding`/price/volume. `bookValue` and `returnOnEquity` sit in the exact same
  payload, unused. An earlier research pass (a delegated Explore agent) reported market-cap
  and quality data as "not found," having checked only the `openbb` provider — an
  independently-verified-incomplete claim (`openbb`'s own client is a fixture-replay-only
  POC stub, not the live path). Reading `fundamentals/client.py` directly found
  `shares_outstanding` already emitted and the two missing fields one line away. This
  changed the plan from "build a new provider" to "extend one field-count away from what's
  already there" — the same "trust but verify a subagent's load-bearing claims" discipline
  applied throughout this session.

## Decision

### Four factors, each backed by data already in flight

- **Value** — book-to-market (`book_value_per_share / price`). Higher = cheaper.
- **Momentum** — trailing total return over a lookback window, computed from real `Quote`
  price history (252 calendar days ≈ 1 trading year, the textbook Jegadeesh-Titman window).
- **Quality** — return on equity, used directly. Genuinely negative for a company running
  at a loss — never clamped or hidden; a clinical-stage biotech at ROE -34% is honest data
  the sleeve should be able to see, not an error to suppress.
- **Size** — negated z-score of `log(market_cap_usd)` (`shares_outstanding × latest price`).
  Log-transformed because market caps span orders of magnitude; negated because the
  small-cap premium tilts toward smaller names.

Cross-sectional z-scoring per factor, averaged into a composite, is a standard, simple,
well-documented methodology — explicitly a documented starting point, not a fitted/
optimized weighting scheme (same posture as `execution_model.py`'s `_IMPACT_COEFFICIENT`):
there is no historical performance data yet to responsibly fit weights against. A ticker's
composite is withheld (`None`, never a fabricated neutral 0.0) below
`DEFAULT_MIN_FACTORS_REQUIRED = 2` of the four factors present — a composite silently
built from three real factors and one guessed one would misreport its own confidence.

### The pure/wiring split, and why the backtest engine lives in `finforge_orchestration`

Following the repo's established layering (verified, not assumed, before writing the
walk-forward loop — `finforge_orchestration` imports `finforge_backtest` in `autopilot.py`
and `reconcile.py`, and the reverse import does not exist anywhere):

- **`finforge_portfolio.factor_exposure`** (pure, no store) — `compute_factor_scores`,
  `tilt_weights`. Same convention as `capacity.py`/`correlation.py`: no NumPy, no
  `finforge_store` import, caller supplies already-extracted raw inputs.
- **`finforge_portfolio.return_stats`** (pure, no store) — `annualized_return_stats`,
  generic over any period-return series, not factor-specific. The t-statistic reported is
  the raw statistic (`mean_excess / (stdev / sqrt(n))`), **never converted to a p-value** —
  that needs a Student's-t CDF this module deliberately does not implement. Presenting an
  un-derived p-value would be exactly the fabricated precision this codebase's "don't
  fabricate rigor" discipline forbids.
- **`finforge_orchestration.factor_exposure_tagging`** (wiring) — bridges point-in-time-fair
  `facts_as_of`/`universe_as_of` reads to the pure scorer, mirroring `capacity_tagging.py`
  exactly. `tag_universe_factor_exposure` is the current-point-in-time reading the CLI view
  uses.
- **`finforge_orchestration.factor_backtest`** (wiring) — the walk-forward loop. This,
  not `finforge_backtest`, is its home: a `finforge_backtest`-hosted engine would need to
  call `tag_universe_factor_exposure`, which lives in `finforge_orchestration` — and
  `finforge_orchestration` already legitimately depends on `finforge_backtest`. The reverse
  edge would be this repo's first circular package dependency, an explicit CLAUDE.md red
  flag ("you're the first to do something this way"). Keeping the walk-forward loop in
  `finforge_orchestration` (which is *already* the layer combining store reads with
  `finforge_portfolio`/`finforge_backtest`-style pure computation) avoids inventing a new
  dependency shape for one feature.

### The walk-forward backtest and its honesty guard

`run_factor_backtest` walks `start` → `end` in fixed `rebalance_days` steps. At each
rebalance date, `tag_universe_factor_exposure` is called with `as_of` set to that date —
point-in-time-fair by construction, the same guarantee the live CLI view relies on, so a
2024 rebalance can never see a fact restated in 2026. The resulting tilt is held until the
next rebalance and scored against the *realized* price move (a `Quote` lookup at the period
end, which is legitimately allowed to be "later" than the decision date — measuring what
happened is not the same as deciding with foreknowledge of it). A ticker missing a price at
either endpoint (a data gap, a mid-period delisting) is dropped from that period's
weighted average and the remainder renormalized, rather than silently contributing a
fabricated 0% return. The benchmark is the equal-weight return of the full
survivorship-safe universe (`universe_as_of`) at the same date — so a delisted ticker
correctly stops being held or benchmarked the moment it leaves the universe, not silently
kept alive.

Three `ReturnStats` are reported: the tilt basket, the benchmark, and the paired
tilt-minus-benchmark excess series (the most direct test of whether the tilt adds anything
over just holding the universe equally weighted). Each is withheld **independently** below
`DEFAULT_MIN_PERIODS_REQUIRED = 12` periods of its *own* series — not bundled behind one
all-or-nothing gate. This was a deliberate correction made while writing the tests: a store
with a full `Quote` history but no fundamentals data yet (an expected early state, not an
error) can honestly report benchmark stats while tilt/excess stay withheld; hiding the
benchmark behind an unrelated gap in a different leg would suppress genuinely computable
information for no honesty benefit.

### View + CLI surface

`view factor-tilt` renders the current point-in-time snapshot (mirrors `capacity.py`'s
table style). `factor-backtest` is a **dedicated top-level command**, not a `view` — it
walks calendar history and is real, potentially heavy computation, so it is never run as a
side effect of any other command. `--start`/`--end` accept bare ISO dates, coerced to UTC
midnight the same way `fundamentals`'s fixtures coerce a naive `observed_at` (ADR-0031's
discipline applied at the CLI boundary too).

## Options considered

1. **Fit the four factors' weights via a historical optimization now (rejected).** No real
   historical performance data exists yet to responsibly fit against — an optimized-looking
   weighting scheme built from nothing would be worse than an honest equal-weighted
   composite, the same reasoning ADR-0034 applied to not inventing a bespoke risk gate for
   options-positioning before any outcomes existed.
2. **Route the factor sleeve through the existing `Hypothesis`/BH-FDR pipeline (rejected).**
   Named explicitly in the plan and confirmed while building: a continuous tilt has no
   discrete resolution event to grade, and shoehorning one in would fabricate a false
   binary outcome.
3. **Put the walk-forward engine in `finforge_backtest` (rejected).** Would require
   `finforge_backtest` to import `finforge_orchestration.factor_exposure_tagging`, the
   reverse of the only dependency edge that exists between these two packages today —
   this repo's first circular package dependency, avoidable at zero cost by placing the
   engine in `finforge_orchestration` instead.
4. **One all-or-nothing honesty gate across tilt/benchmark/excess stats (rejected).**
   Simpler, but caught by a test written against a realistic "benchmark data exists, factor
   data doesn't yet" scenario: it would hide a genuinely sufficient, honest benchmark
   reading behind an unrelated tilt-side gap. Independent per-series gating reports exactly
   what each series can honestly support.
5. **Report a p-value alongside the t-stat (rejected).** Would require implementing a
   Student's-t CDF this module deliberately omits; presenting a derived p-value without
   that machinery would be fabricated precision. The raw t-stat plus the conventional
   rule-of-thumb interpretation is left to the report's reader.

## Consequences

- **Positive:** a fourth, genuinely new edge category now exists end to end — real
  data → pure scoring → point-in-time-fair tagging → a long-horizon walk-forward
  verification distinct from, and complementary to, BH-FDR confirmation. `return_stats.py`
  is generic and reusable for any future return series, not locked to this sleeve.
- **Negative:** the composite's equal-weighted z-score methodology is explicitly ungrounded
  until real historical performance accrues to responsibly fit against — this is named, not
  hidden, but it is a real limitation today. The four-factor set omits other canonical
  factors (e.g. low-volatility) that could be added later following the same pattern.
- **Neutral:** the factor sleeve does not participate in the `Hypothesis`/evolution/BH-FDR
  machinery at all, by design — it is verified on its own terms, not integrated into the
  rest of the system's grading loop.

## Follow-ups

- **Run a real, live, multi-year historical backtest** (`factor-backtest` against real
  ingested history, not the fixture-scale walk-forward this ADR's tests exercise).
  Deliberately **not** done as part of this pass — it is a heavy, real network/ingestion
  operation, and the session's own git-push incident (ADR-adjacent lesson, saved as a
  standing feedback memory) is exactly the reason to name this as an explicit next step
  rather than silently run it.
- **Deploy a small real paper position based on that backtest**, once it exists — the
  plan's own stated reason to start this phase early ("the discipline test can't wait").
  Also deliberately **not** done here: it is a real (if paper-only) capital-allocation
  action into the shared paper account, and belongs in its own reviewed change, not folded
  silently into this one.
- Revisit `DEFAULT_MOMENTUM_LOOKBACK_DAYS` (252), `DEFAULT_MIN_FACTORS_REQUIRED` (2),
  `DEFAULT_MIN_PERIODS_REQUIRED` (12), and `DEFAULT_RISK_FREE_RATE_ANNUAL` (0.04) once the
  live backtest above produces real numbers to calibrate against — all four are documented,
  conservative starting points today, named as such in code.
- Consider adding a low-volatility factor once a real volatility data source exists,
  following the exact extension pattern this ADR establishes.

## References

- `packages/portfolio/src/finforge_portfolio/factor_exposure.py`,
  `packages/portfolio/src/finforge_portfolio/return_stats.py`
- `packages/orchestration/src/finforge_orchestration/factor_exposure_tagging.py`,
  `packages/orchestration/src/finforge_orchestration/factor_backtest.py`
- `packages/providers/src/finforge_providers/fundamentals/client.py` (the two-field
  extension)
- `packages/views/src/finforge_views/factor_exposure.py`,
  `packages/views/src/finforge_views/factor_backtest.py`
- `packages/cli/src/finforge_cli/__main__.py` (`view factor-tilt`, `factor-backtest`)
- ADR-0030 (names Phase G's scope and the "start the discipline clock early" rationale)
- ADR-0033 (`capacity_tagging.py`'s pure/wiring split, mirrored here)
