"""Factor-exposure tagging — point-in-time-fair inputs for the factor sleeve (ADR-0036).

Bridges the store's point-in-time-fair ``Quote``/``FundamentalMetric`` history
to the pure ``finforge_portfolio.factor_exposure`` computation — the same
pure-computation/store-wiring split ``capacity_tagging.py`` established for
ADR-0033: this module owns the store read and windowing, ``factor_exposure``
stays free of any ``finforge_store`` import (verified by the same
import-linter contract that already governs every other ``finforge_portfolio``
module).

**Observational only**, same posture as ``capacity_tagging.py``: nothing here
gates discovery, scoring, or placement. It produces a ``FactorTiltReport`` for
the CLI/view layer's current-point-in-time reading, and for
``factor_backtest.py``'s walk-forward loop to call once per historical
rebalance date — the latter is exactly why this must stay point-in-time-fair
rather than reading "latest known" data: a backtest that let a 2024 rebalance
see 2026-restated fundamentals would be look-ahead bias baked into the
verification step meant to catch it.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from finforge_core.enums import FactKind
from finforge_core.logging import get_logger
from finforge_core.models.facts import Fact, FundamentalMetric, Quote
from finforge_portfolio.factor_exposure import (
    DEFAULT_MIN_FACTORS_REQUIRED,
    FactorTiltReport,
    RawFactorInputs,
    compute_factor_scores,
)
from finforge_store.db import EvidenceStore
from finforge_store.queries.temporal import facts_as_of, universe_as_of

logger = get_logger("orchestration.factor_exposure_tagging")

# ~1 trading year - the standard, textbook momentum lookback (Jegadeesh &
# Titman). A documented starting point, not a fitted parameter: this sleeve
# has no historical performance data yet to responsibly tune it against (same
# posture as execution_model.py's _IMPACT_COEFFICIENT).
DEFAULT_MOMENTUM_LOOKBACK_DAYS = 252

# Mirrors derivation._SHARES_METRICS exactly - shares_outstanding is already
# load-bearing for structural_floor_pct, reused here rather than duplicated
# with a different name.
_SHARES_METRICS = frozenset({"shares_outstanding", "shares", "share_count"})
_BOOK_VALUE_METRICS = frozenset({"book_value_per_share"})
_ROE_METRICS = frozenset({"return_on_equity"})


def _latest_metric(facts: Sequence[Fact], names: frozenset[str]) -> float | None:
    candidates = [f for f in facts if isinstance(f, FundamentalMetric) and f.metric_name in names]
    if not candidates:
        return None
    latest = max(candidates, key=lambda f: f.observed_at)
    return float(latest.metric_value)


def _trailing_return_pct(quotes: Sequence[Quote], *, lookback_days: int) -> float | None:
    """Total return from the oldest to the newest quote in the trailing window.

    ``None`` when fewer than two quotes fall in the window — a single price
    point cannot support a return calculation, and this must never silently
    report 0.0 (a real, honest "no momentum" reading looks identical to
    "insufficient data" unless the two are kept distinct as None vs. 0.0).
    """
    window = quotes[-lookback_days:]
    if len(window) < 2:
        return None
    start_price = float(window[0].price)
    end_price = float(window[-1].price)
    if start_price <= 0:
        return None
    return (end_price - start_price) / start_price


def factor_inputs_for_ticker(
    store: EvidenceStore,
    ticker: str,
    *,
    as_of: datetime,
    momentum_lookback_days: int = DEFAULT_MOMENTUM_LOOKBACK_DAYS,
) -> RawFactorInputs:
    """One ticker's real, point-in-time-fair factor inputs as of ``as_of``.

    ``facts_as_of`` returns oldest-first, so the last element of each
    kind-filtered list is the latest fact known as of the cutoff.
    """
    quotes = [
        f
        for f in facts_as_of(store, ticker, as_of, kind=FactKind.QUOTE.value)
        if isinstance(f, Quote)
    ]
    metrics = facts_as_of(store, ticker, as_of, kind=FactKind.FUNDAMENTAL_METRIC.value)

    latest_quote = quotes[-1] if quotes else None
    price = float(latest_quote.price) if latest_quote is not None else None
    shares = _latest_metric(metrics, _SHARES_METRICS)
    market_cap = price * shares if price is not None and shares is not None else None

    return RawFactorInputs(
        ticker=ticker,
        price=price,
        book_value_per_share=_latest_metric(metrics, _BOOK_VALUE_METRICS),
        return_on_equity=_latest_metric(metrics, _ROE_METRICS),
        market_cap_usd=market_cap,
        trailing_return_pct=_trailing_return_pct(quotes, lookback_days=momentum_lookback_days),
    )


def tag_universe_factor_exposure(
    store: EvidenceStore,
    *,
    as_of: datetime,
    momentum_lookback_days: int = DEFAULT_MOMENTUM_LOOKBACK_DAYS,
    min_factors_required: int = DEFAULT_MIN_FACTORS_REQUIRED,
) -> FactorTiltReport:
    """Cross-sectional factor tilt report for the survivorship-safe universe as of ``as_of``."""
    inputs = [
        factor_inputs_for_ticker(
            store, ticker, as_of=as_of, momentum_lookback_days=momentum_lookback_days
        )
        for ticker in universe_as_of(store, as_of)
    ]
    report = compute_factor_scores(inputs, min_factors_required=min_factors_required)
    logger.info("factor_tilt_tagged", n_tickers=len(report.scores), as_of=as_of.isoformat())
    return report
