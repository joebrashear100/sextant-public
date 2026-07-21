"""Alpaca paper-trading broker — implements ``execution.BrokerAdapter``.

This is the one place the deterministic core touches a live broker, so the
safety rails are asserted *here*:

- **Paper-only.** The base URL is hard-pinned to Alpaca's paper endpoint and the
  constructor raises ``PaperOnlyError`` for any other host. There is no code path
  to a live brokerage account in this module.
- **Position cap.** Every order is re-checked against the rubric's $2,000
  single-position cap (defense-in-depth; ``plan_entry`` already enforces it).
- **Dry-run.** ``dry_run=True`` short-circuits every order to a synthetic
  ``OrderResult`` with no network call.

Credentials come from ``ALPACA_API_KEY`` / ``ALPACA_SECRET_KEY``. The HTTP calls
go through small ``_get``/``_post`` methods so tests can patch them without real
network; production uses httpx (proxy + CA bundle from the environment).
"""

from __future__ import annotations

import os
from typing import Any

import httpx
from finforge_core.logging import get_logger

from finforge_orchestration.execution import POSITION_CAP_USD, OrderIntent, OrderResult

logger = get_logger("orchestration.brokers.alpaca")

PAPER_BASE_URL = "https://paper-api.alpaca.markets"
_TIMEOUT_SEC = 10.0
DRY_RUN_EQUITY_USD = 100_000.0  # offline default so dry-run needs no credentials


class PaperOnlyError(RuntimeError):
    """Raised when a non-paper Alpaca endpoint is configured."""


class AlpacaBroker:
    """Paper-only Alpaca adapter. Structurally satisfies ``BrokerAdapter``."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        secret_key: str | None = None,
        base_url: str = PAPER_BASE_URL,
        dry_run: bool = False,
    ) -> None:
        if "paper-api" not in base_url:
            raise PaperOnlyError(
                f"AlpacaBroker is paper-only; refusing base_url {base_url!r}. "
                "Live trading is intentionally not reachable from this module."
            )
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key or os.environ.get("ALPACA_API_KEY", "")
        self._secret_key = secret_key or os.environ.get("ALPACA_SECRET_KEY", "")
        self._dry_run = dry_run

    @property
    def dry_run(self) -> bool:
        return self._dry_run

    def submit(self, intent: OrderIntent) -> OrderResult:
        """Submit a (paper) order for a sized, deployable intent.

        The $2,000 single-position cap is enforced upstream by ``OrderIntent``
        (``notional_usd <= POSITION_CAP_USD``) and ``plan_entry``; the assert is
        a defense-in-depth tripwire should that ever regress.
        """
        assert intent.notional_usd <= POSITION_CAP_USD, "position cap regressed upstream"
        if self._dry_run:
            logger.info("alpaca_dry_run", ticker=intent.ticker, notional=intent.notional_usd)
            return OrderResult(
                client_order_id=intent.client_order_id,
                broker_order_id=f"dry-{intent.client_order_id}",
                ticker=intent.ticker,
                submitted_notional_usd=intent.notional_usd,
                status="dry_run",
            )
        payload: dict[str, Any] = {
            "symbol": intent.ticker,
            "notional": str(intent.notional_usd),
            "side": intent.side,
            "type": intent.order_type,
            "time_in_force": intent.time_in_force,
            "client_order_id": intent.client_order_id,
        }
        if intent.order_type == "limit" and intent.limit_price is not None:
            payload["limit_price"] = str(intent.limit_price)
        resp = self._post("/v2/orders", payload)
        logger.info("alpaca_order", ticker=intent.ticker, status=resp.get("status"))
        return OrderResult(
            client_order_id=resp.get("client_order_id", intent.client_order_id),
            broker_order_id=str(resp["id"]),
            ticker=intent.ticker,
            submitted_notional_usd=intent.notional_usd,
            status=str(resp.get("status", "accepted")),
        )

    def get_account_equity(self) -> float:
        """Current paper-account equity (used as the sizing base).

        In dry-run mode returns an offline default so a cycle needs no
        credentials; live mode reads the real paper-account equity.
        """
        if self._dry_run:
            return DRY_RUN_EQUITY_USD
        return float(self._get("/v2/account")["equity"])

    # ---- HTTP seam (patched in tests) ----

    def _headers(self) -> dict[str, str]:
        if not self._api_key or not self._secret_key:
            raise RuntimeError("ALPACA_API_KEY / ALPACA_SECRET_KEY not set; cannot call Alpaca")
        return {
            "APCA-API-KEY-ID": self._api_key,
            "APCA-API-SECRET-KEY": self._secret_key,
        }

    def _get(self, path: str) -> dict[str, Any]:
        with httpx.Client(timeout=_TIMEOUT_SEC) as client:
            r = client.get(f"{self._base_url}{path}", headers=self._headers())
            r.raise_for_status()
            data: dict[str, Any] = r.json()
            return data

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        with httpx.Client(timeout=_TIMEOUT_SEC) as client:
            r = client.post(f"{self._base_url}{path}", headers=self._headers(), json=payload)
            r.raise_for_status()
            data: dict[str, Any] = r.json()
            return data
