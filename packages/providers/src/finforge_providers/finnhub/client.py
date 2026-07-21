"""Finnhub adapter. Fetches quote facts; expands to news/earnings in MVP.

Test mode reads JSON fixtures from ``tests/fixtures/finnhub/`` instead of
hitting the API. Production reads ``FINNHUB_API_KEY`` from env.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from decimal import Decimal
from importlib.resources import files
from pathlib import Path
from typing import Any

import httpx
from finforge_core.logging import get_logger
from finforge_core.models.facts import Quote, utcnow

from finforge_providers._common import fixture_mode_active, with_retries

logger = get_logger("providers.finnhub")

_API_BASE = "https://finnhub.io/api/v1"
_TIMEOUT_SEC = 5.0


def _fixture_path(ticker: str, endpoint: str) -> Path:
    """Locate per-ticker fixture file: provider package fixtures dir."""
    base = files("finforge_providers").joinpath("finnhub").joinpath("fixtures")
    return Path(str(base.joinpath(f"{ticker.upper()}_{endpoint}.json")))


class FinnhubProvider:
    """Implements core.protocols.Provider."""

    name = "finnhub"

    def __init__(self, api_key: str | None = None, base_url: str = _API_BASE) -> None:
        self._api_key = api_key or os.environ.get("FINNHUB_API_KEY", "")
        self._base_url = base_url

    def fetch(self, ticker: str) -> list[Quote]:
        """POC: returns one quote per fetch. MVP expands to news/earnings/etc."""
        return [self._fetch_quote(ticker)]

    def _fetch_quote(self, ticker: str) -> Quote:
        payload = self._call("quote", ticker)
        observed_unix = int(payload.get("t", 0))
        observed_at = datetime.fromtimestamp(observed_unix, tz=UTC) if observed_unix else utcnow()
        return Quote(
            ticker=ticker.upper(),
            source=f"{self.name}:quote",
            fetched_at=utcnow(),
            observed_at=observed_at,
            price=Decimal(str(payload["c"])),
            currency="USD",
            bid=Decimal(str(payload["b"])) if payload.get("b") else None,
            ask=Decimal(str(payload["a"])) if payload.get("a") else None,
        )

    def _call(self, endpoint: str, ticker: str) -> dict[str, Any]:
        if fixture_mode_active():
            path = _fixture_path(ticker, endpoint)
            if not path.exists():
                raise FileNotFoundError(
                    f"Fixture missing for {ticker} {endpoint}: expected {path}. "
                    "Capture the response then run tests again."
                )
            return json.loads(path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]
        return self._http_get(endpoint, ticker)

    @with_retries
    def _http_get(self, endpoint: str, ticker: str) -> dict[str, Any]:
        if not self._api_key:
            raise RuntimeError("FINNHUB_API_KEY not set; cannot make live call")
        params = {"symbol": ticker.upper(), "token": self._api_key}
        with httpx.Client(timeout=_TIMEOUT_SEC) as client:
            response = client.get(f"{self._base_url}/{endpoint}", params=params)
            response.raise_for_status()
            data: dict[str, Any] = response.json()
            logger.info("finnhub_call", endpoint=endpoint, ticker=ticker)
            return data
