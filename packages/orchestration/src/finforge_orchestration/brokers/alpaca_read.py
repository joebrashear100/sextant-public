"""Read-only Alpaca client for reconciliation — fills, positions, activities.

Mirrors ``alpaca.py`` exactly where it matters: the trading host is hard-pinned
to the paper endpoint (``PaperOnlyError`` otherwise), credentials come from
``ALPACA_API_KEY`` / ``ALPACA_SECRET_KEY``, and all HTTP goes through small
``_get`` seams that tests monkeypatch. This client never places, cancels, or
modifies anything — reconciliation is strictly an observer.
"""

from __future__ import annotations

import os
from typing import Any

import httpx
from finforge_core.logging import get_logger

from finforge_orchestration.brokers.alpaca import PAPER_BASE_URL, PaperOnlyError

logger = get_logger("orchestration.brokers.alpaca_read")

DATA_BASE_URL = "https://data.alpaca.markets"
_TIMEOUT_SEC = 10.0


class AlpacaReadClient:
    """Read-only paper-account observer. No order-placing code path exists here."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        secret_key: str | None = None,
        base_url: str = PAPER_BASE_URL,
        data_url: str = DATA_BASE_URL,
    ) -> None:
        if "paper-api" not in base_url:
            raise PaperOnlyError(
                f"AlpacaReadClient is paper-only; refusing base_url {base_url!r}."
            )
        self._base_url = base_url.rstrip("/")
        self._data_url = data_url.rstrip("/")
        self._api_key = api_key or os.environ.get("ALPACA_API_KEY", "")
        self._secret_key = secret_key or os.environ.get("ALPACA_SECRET_KEY", "")

    def list_positions(self) -> list[dict[str, Any]]:
        """Current open positions (GET /v2/positions)."""
        data = self._get(f"{self._base_url}/v2/positions")
        return [dict(p) for p in data] if isinstance(data, list) else []

    def get_order_by_client_id(self, client_order_id: str) -> dict[str, Any] | None:
        """Look one order up by our client_order_id; None when the broker has no record."""
        try:
            data = self._get(
                f"{self._base_url}/v2/orders:by_client_order_id",
                params={"client_order_id": client_order_id},
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return None
            raise
        return dict(data) if isinstance(data, dict) else None

    def list_fill_activities(self, *, after: str) -> list[dict[str, Any]]:
        """FILL account activities after a timestamp — the authoritative exit record."""
        data = self._get(
            f"{self._base_url}/v2/account/activities/FILL",
            params={"after": after},
        )
        return [dict(a) for a in data] if isinstance(data, list) else []

    def latest_price(self, symbol: str) -> float | None:
        """Latest trade price from the data API (IEX feed); None on any failure."""
        try:
            data = self._get(
                f"{self._data_url}/v2/stocks/{symbol}/trades/latest",
                params={"feed": "iex"},
            )
        except httpx.HTTPError:
            logger.warning("latest_price_failed", ticker=symbol)
            return None
        if isinstance(data, dict):
            trade = data.get("trade")
            if isinstance(trade, dict) and "p" in trade:
                return float(trade["p"])
        return None

    # ---- HTTP seam (patched in tests) ----

    def _headers(self) -> dict[str, str]:
        if not self._api_key or not self._secret_key:
            raise RuntimeError("ALPACA_API_KEY / ALPACA_SECRET_KEY not set; cannot call Alpaca")
        return {
            "APCA-API-KEY-ID": self._api_key,
            "APCA-API-SECRET-KEY": self._secret_key,
        }

    def _get(self, url: str, *, params: dict[str, str] | None = None) -> Any:
        with httpx.Client(timeout=_TIMEOUT_SEC) as client:
            r = client.get(url, headers=self._headers(), params=params)
            r.raise_for_status()
            return r.json()
