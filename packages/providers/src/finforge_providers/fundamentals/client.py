"""Live fundamentals adapter (yfinance-backed) — hard evidence for the floor.

Emits :class:`FundamentalMetric` facts whose ``metric_name`` values match what
``finforge_orchestration.derivation.structural_floor_pct`` reads:

* ``cash``               — in ``derivation._CASH_METRICS``
* ``shares_outstanding`` — in ``derivation._SHARES_METRICS``

Together with the latest :class:`Quote` those let the structural downside floor
(Stage-3 disqualifier #1) fire from real balance-sheet data instead of a judge
assertion. A third ``avg_dollar_volume`` metric carries a real trailing ADV so
the Stage-4 liquidity picture can be corroborated from hard data too.

``book_value_per_share`` and ``return_on_equity`` (ADR-0036, Phase G) are two
more fields already sitting in the same ``yf.Ticker(...).info`` payload this
provider was already calling, extracted the same way ``avg_dollar_volume`` is:
no new endpoint, no new provider. They feed
``finforge_portfolio.factor_exposure``'s value/quality factor scores —
``shares_outstanding`` (already emitted) times the latest ``Quote.price``
gives the size factor's market cap, so the factor sleeve's four scores
(value, momentum, quality, size) rest on real data from exactly two sources:
this provider and ``Quote`` price history. Neither field feeds
``derivation.structural_floor_pct`` — that contract is intentionally
unchanged (verified by ``test_metric_names_match_derivation_contract``
continuing to pass unmodified).

Fixture-replay-first (``FINFORGE_FIXTURE_MODE=1``), exactly like the ``yfinance``
and ``finance_toolkit`` adapters; the live yfinance call is lazy-imported and
reserved for non-CI runs. yfinance is unofficial and fragile, so the live path is
best-effort — the values are *evidence inputs*, never a fabricated thesis.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal
from importlib.resources import files
from pathlib import Path
from typing import Any

from finforge_core.logging import get_logger
from finforge_core.models.facts import FundamentalMetric, utcnow

from finforge_providers._common import fixture_mode_active

logger = get_logger("providers.fundamentals")

# Metric names are load-bearing: they must match derivation._CASH_METRICS /
# _SHARES_METRICS so structural_floor_pct picks them up without a derivation
# change. Do not rename without updating derivation.py in lockstep.
_CASH_METRIC = "cash"
_SHARES_METRIC = "shares_outstanding"
_ADV_METRIC = "avg_dollar_volume"
# Consumed by finforge_portfolio.factor_exposure (ADR-0036), not derivation.py -
# renaming these only requires updating the factor-exposure wiring.
_BOOK_VALUE_METRIC = "book_value_per_share"
_ROE_METRIC = "return_on_equity"


def _fixture_path(ticker: str, endpoint: str) -> Path:
    base = files("finforge_providers").joinpath("fundamentals").joinpath("fixtures")
    return Path(str(base.joinpath(f"{ticker.upper()}_{endpoint}.json")))


class FundamentalsProvider:
    """Implements core.protocols.Provider; emits ``FundamentalMetric`` facts."""

    name = "fundamentals"

    def fetch(self, ticker: str) -> list[FundamentalMetric]:
        payload = self._call("fundamentals", ticker)
        observed_at = datetime.fromisoformat(payload["observed_at"])
        if observed_at.tzinfo is None:
            observed_at = observed_at.replace(tzinfo=UTC)
        period = payload.get("period", "TTM")
        out: list[FundamentalMetric] = []
        for name, value in payload["metrics"].items():
            if value is None:
                continue
            out.append(
                FundamentalMetric(
                    ticker=ticker.upper(),
                    source=f"{self.name}:{name}",
                    fetched_at=utcnow(),
                    observed_at=observed_at,
                    metric_name=name,
                    metric_value=Decimal(str(value)),
                    period=period,
                )
            )
        return out

    def _call(self, endpoint: str, ticker: str) -> dict[str, Any]:
        if fixture_mode_active():
            path = _fixture_path(ticker, endpoint)
            if not path.exists():
                raise FileNotFoundError(
                    f"Fixture missing for {ticker} {endpoint}: expected {path}."
                )
            return json.loads(path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]
        return self._yf_call(ticker)

    def _yf_call(self, ticker: str) -> dict[str, Any]:
        # Lazy import; yfinance is heavyweight and not needed in CI / fixture mode.
        import yfinance as yf  # noqa: PLC0415

        info = yf.Ticker(ticker.upper()).info
        cash = info.get("totalCash")
        shares = info.get("sharesOutstanding")
        price = info.get("currentPrice") or info.get("regularMarketPreviousClose")
        avg_volume = info.get("averageVolume")
        adv = float(price) * float(avg_volume) if price and avg_volume else None
        book_value = info.get("bookValue")
        roe = info.get("returnOnEquity")
        logger.info("fundamentals_call", ticker=ticker.upper(), has_cash=cash is not None)
        return {
            "observed_at": utcnow().isoformat(),
            "period": "TTM",
            "metrics": {
                _CASH_METRIC: float(cash) if cash is not None else None,
                _SHARES_METRIC: float(shares) if shares is not None else None,
                _ADV_METRIC: adv,
                _BOOK_VALUE_METRIC: float(book_value) if book_value is not None else None,
                _ROE_METRIC: float(roe) if roe is not None else None,
            },
        }
