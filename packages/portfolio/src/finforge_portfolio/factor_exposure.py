"""Factor/risk-premia exposure scoring: value, momentum, quality, size (ADR-0036).

Pure-Python implementation, no NumPy — same convention as ``correlation.py``
(small samples, POC scale). Every score a ticker cannot honestly support from
real data is ``None``, never a fabricated neutral/zero: a composite silently
built from three real factors and one guessed one would misreport its own
confidence.

Four real, currently-computable factors, each backed by data already flowing
through the system (no speculative new provider — ``fundamentals/client.py``
was extended, ADR-0036, to surface two fields already sitting in the same
``yf.Ticker(...).info`` payload it was already calling):

* **Value**    — book-to-market (``book_value_per_share / price``). Higher =
  cheaper.
* **Momentum** — trailing total return over the caller-supplied lookback
  window, computed from real ``Quote`` price history. This module never reads
  the store — the orchestration layer derives the trailing return and passes
  it in, the same pure/wiring split every other ``finforge_portfolio`` module
  already uses (see ``finforge_orchestration.capacity_tagging`` for the
  precedent).
* **Quality**  — return on equity, used directly (already a ratio). Higher =
  more profitable per dollar of equity. Genuinely negative for a company
  running at a loss — never clamped or hidden; a clinical-stage biotech with
  ROE of -34% is honest data, not an error.
* **Size**     — the small-cap premium tilts toward SMALLER names, so the
  score is the negated z-score of ``log(market_cap_usd)``. Log-transformed
  because market caps span orders of magnitude; a raw z-score would be
  dominated by the largest names in the sample.

Cross-sectional z-scoring (per factor, across the supplied universe) puts all
four factors on a comparable scale before averaging into a composite. This is
a standard, simple, well-documented factor-investing methodology — not a
fitted/optimized weighting scheme, since there is no historical performance
data yet to responsibly fit weights against (same posture as
``execution_model.py``'s ``_IMPACT_COEFFICIENT``: an honest starting point,
not a number dressed up as more precise than it is).
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict, Field

# Below this many of the four factors present, a ticker's composite is
# withheld (None) rather than averaging over too thin a signal — mirrors
# calibration.py's min_sample honesty guard, applied per-ticker instead of
# to the whole report.
DEFAULT_MIN_FACTORS_REQUIRED = 2


class RawFactorInputs(BaseModel):
    """One ticker's real, un-normalized inputs as of a moment. Any may be None."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ticker: str
    price: float | None
    book_value_per_share: float | None
    return_on_equity: float | None
    market_cap_usd: float | None
    trailing_return_pct: float | None


class FactorScore(BaseModel):
    """One ticker's cross-sectional factor scores, z-scored against its universe."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ticker: str
    value_score: float | None
    momentum_score: float | None
    quality_score: float | None
    size_score: float | None
    composite_score: float | None
    factors_available: int = Field(ge=0, le=4)


class FactorTiltReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    scores: list[FactorScore]
    min_factors_required: int


def _book_to_market(inputs: RawFactorInputs) -> float | None:
    if inputs.price is None or inputs.price <= 0 or inputs.book_value_per_share is None:
        return None
    return inputs.book_value_per_share / inputs.price


def _log_market_cap(inputs: RawFactorInputs) -> float | None:
    if inputs.market_cap_usd is None or inputs.market_cap_usd <= 0:
        return None
    return math.log(inputs.market_cap_usd)


def _zscore(raw: dict[str, float]) -> dict[str, float]:
    """z-score a ``{ticker: value}`` mapping.

    Fewer than 2 values means there is no real dispersion to score against —
    every ticker gets 0.0 (neutral), not a divide-by-zero or a fabricated
    spread.
    """
    if len(raw) < 2:
        return dict.fromkeys(raw, 0.0)
    values = list(raw.values())
    mean = sum(values) / len(values)
    variance = sum((v - mean) ** 2 for v in values) / len(values)
    stdev = math.sqrt(variance)
    if stdev == 0:
        return dict.fromkeys(raw, 0.0)
    return {ticker: (v - mean) / stdev for ticker, v in raw.items()}


def compute_factor_scores(
    inputs: Sequence[RawFactorInputs],
    *,
    min_factors_required: int = DEFAULT_MIN_FACTORS_REQUIRED,
) -> FactorTiltReport:
    """Cross-sectionally z-score four factors across ``inputs``, then average into a composite.

    Missing raw data means a missing factor score, never a fabricated neutral
    value — a ticker's composite averages only the factors it actually has,
    and is withheld entirely (``None``) below ``min_factors_required``.
    """
    book_to_market: dict[str, float] = {}
    log_cap: dict[str, float] = {}
    for i in inputs:
        bm = _book_to_market(i)
        if bm is not None:
            book_to_market[i.ticker] = bm
        lc = _log_market_cap(i)
        if lc is not None:
            log_cap[i.ticker] = lc

    momentum_raw = {
        i.ticker: i.trailing_return_pct for i in inputs if i.trailing_return_pct is not None
    }
    quality_raw = {i.ticker: i.return_on_equity for i in inputs if i.return_on_equity is not None}

    value_z = _zscore(book_to_market)
    momentum_z = _zscore(momentum_raw)
    quality_z = _zscore(quality_raw)
    size_z = {ticker: -z for ticker, z in _zscore(log_cap).items()}  # smaller cap -> higher score

    scores: list[FactorScore] = []
    for i in inputs:
        v = value_z.get(i.ticker)
        m = momentum_z.get(i.ticker)
        q = quality_z.get(i.ticker)
        s = size_z.get(i.ticker)
        available = [x for x in (v, m, q, s) if x is not None]
        composite = (
            sum(available) / len(available) if len(available) >= min_factors_required else None
        )
        scores.append(
            FactorScore(
                ticker=i.ticker,
                value_score=v,
                momentum_score=m,
                quality_score=q,
                size_score=s,
                composite_score=composite,
                factors_available=len(available),
            )
        )
    return FactorTiltReport(scores=scores, min_factors_required=min_factors_required)


def tilt_weights(report: FactorTiltReport, *, top_n: int | None = None) -> dict[str, float]:
    """Equal-weight the top ``top_n`` composite-score tickers (all ranked if ``top_n`` is None).

    A ticker with a withheld (``None``) composite never receives weight — an
    unranked ticker is excluded, never defaulted into an equal share.
    """
    scored: list[tuple[str, float]] = []
    for s in report.scores:
        if s.composite_score is not None:
            scored.append((s.ticker, s.composite_score))
    ranked = sorted(scored, key=lambda pair: pair[1], reverse=True)
    selected = ranked[:top_n] if top_n is not None else ranked
    if not selected:
        return {}
    weight = 1.0 / len(selected)
    return {ticker: weight for ticker, _ in selected}
