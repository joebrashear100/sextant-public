"""yfinance adapter for cross-check.

POC minimum: fetches a quote. Implemented as fixture-replay-first; the real
yfinance call is reserved for live runs (gated by env, not in CI).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal
from importlib.resources import files
from pathlib import Path
from typing import Any

from finforge_core.logging import get_logger
from finforge_core.models.facts import Quote, utcnow

from finforge_providers._common import fixture_mode_active

logger = get_logger("providers.yfinance")


def _fixture_path(ticker: str, endpoint: str) -> Path:
    base = files("finforge_providers").joinpath("yfinance").joinpath("fixtures")
    return Path(str(base.joinpath(f"{ticker.upper()}_{endpoint}.json")))


class YFinanceProvider:
    """Implements core.protocols.Provider."""

    name = "yfinance"

    def fetch(self, ticker: str) -> list[Quote]:
        return [self._fetch_quote(ticker)]

    def _fetch_quote(self, ticker: str) -> Quote:
        payload = self._call("quote", ticker)
        observed_at = datetime.fromisoformat(payload["observed_at"])
        if observed_at.tzinfo is None:
            observed_at = observed_at.replace(tzinfo=UTC)
        return Quote(
            ticker=ticker.upper(),
            source=f"{self.name}:quote",
            fetched_at=utcnow(),
            observed_at=observed_at,
            price=Decimal(str(payload["price"])),
            currency=payload.get("currency", "USD"),
            volume=int(payload["volume"]) if payload.get("volume") is not None else None,
        )

    def _call(self, endpoint: str, ticker: str) -> dict[str, Any]:
        if fixture_mode_active():
            path = _fixture_path(ticker, endpoint)
            if not path.exists():
                raise FileNotFoundError(
                    f"Fixture missing for {ticker} {endpoint}: expected {path}."
                )
            return json.loads(path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]
        return self._yf_call(endpoint, ticker)

    def _yf_call(self, endpoint: str, ticker: str) -> dict[str, Any]:
        # Lazy import; yfinance is heavyweight and not needed in CI / fixture mode.
        import yfinance as yf  # noqa: PLC0415

        t = yf.Ticker(ticker.upper())
        info = t.fast_info
        logger.info("yfinance_call", endpoint=endpoint, ticker=ticker)
        return {
            "observed_at": utcnow().isoformat(),
            "price": float(info.last_price),
            "currency": info.currency or "USD",
            "volume": int(getattr(info, "last_volume", 0)) or None,
        }
