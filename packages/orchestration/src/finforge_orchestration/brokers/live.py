"""Real-money Alpaca broker — the quadruple-gated live path (Phase 7).

The paper broker (``alpaca.AlpacaBroker``) refuses any non-paper endpoint, on
purpose. This module is the ONLY place a live-money endpoint is reachable, and it is
reachable only through :func:`build_live_broker`, which enforces four independent
locks before it will hand back a broker:

1. ``FINFORGE_LIVE_MONEY=1`` in the environment (an explicit, deliberate opt-in).
2. a ``live_money`` promotion row for the hypothesis (recorded by
   ``promotion.promote_to_live`` only after ITS four gates - FDR-confirmed, MC gate,
   kill switch, typed phrase).
3. the kill switch armed in the store at construction time.
4. the ``$2,000`` single-position cap, re-asserted on every order.

:class:`LiveAlpacaBroker` cannot be constructed directly: its constructor demands a
private grant token that only :func:`build_live_broker` (after the checks) can pass.
So there is no accidental path to a live order - and NOTHING in the autonomous loop
calls this; it exists solely for a deliberate, human-driven action. Every
construction and every order is logged at warning level as a P0-worthy event.
"""

from __future__ import annotations

import os
from typing import Any

import httpx
from finforge_core.logging import get_logger
from finforge_store.db import EvidenceStore
from finforge_store.queries.orders import get_autotrade_enabled
from finforge_store.queries.promotions import is_live_promoted

from finforge_orchestration.execution import POSITION_CAP_USD, OrderIntent, OrderResult

logger = get_logger("orchestration.brokers.live")

LIVE_BASE_URL = "https://api.alpaca.markets"
LIVE_MONEY_ENV = "FINFORGE_LIVE_MONEY"
_TIMEOUT_SEC = 10.0


class LiveMoneyDisabledError(RuntimeError):
    """Raised when a live-money broker is requested but a gate does not hold."""


class _Grant:
    """Unforgeable construction token - only this module can mint one."""


_GRANT = _Grant()


class LiveAlpacaBroker:
    """Live-money Alpaca adapter. Constructable ONLY via :func:`build_live_broker`."""

    def __init__(
        self,
        *,
        _authorization: _Grant,
        hypothesis_id: str,
        api_key: str | None = None,
        secret_key: str | None = None,
    ) -> None:
        if _authorization is not _GRANT:
            raise LiveMoneyDisabledError(
                "LiveAlpacaBroker cannot be constructed directly; use build_live_broker "
                "so every real-money gate is enforced."
            )
        self._hypothesis_id = hypothesis_id
        self._base_url = LIVE_BASE_URL
        self._api_key = api_key or os.environ.get("ALPACA_API_KEY", "")
        self._secret_key = secret_key or os.environ.get("ALPACA_SECRET_KEY", "")
        logger.warning("LIVE_MONEY_BROKER_CONSTRUCTED", hypothesis_id=hypothesis_id)

    @property
    def dry_run(self) -> bool:
        return False

    def submit(self, intent: OrderIntent) -> OrderResult:
        """Place a REAL order. The $2k cap is a hard tripwire; every order is P0-logged."""
        if intent.notional_usd > POSITION_CAP_USD:
            raise LiveMoneyDisabledError(
                f"position cap: {intent.notional_usd} > {POSITION_CAP_USD}"
            )
        logger.warning(
            "LIVE_MONEY_ORDER",
            ticker=intent.ticker,
            notional=intent.notional_usd,
            hypothesis_id=self._hypothesis_id,
        )
        payload: dict[str, Any] = {
            "symbol": intent.ticker,
            "notional": str(intent.notional_usd),
            "side": intent.side,
            "type": intent.order_type,
            "time_in_force": intent.time_in_force,
            "client_order_id": intent.client_order_id,
        }
        resp = self._post("/v2/orders", payload)
        return OrderResult(
            client_order_id=resp.get("client_order_id", intent.client_order_id),
            broker_order_id=str(resp["id"]),
            ticker=intent.ticker,
            submitted_notional_usd=intent.notional_usd,
            status=str(resp.get("status", "accepted")),
        )

    def get_account_equity(self) -> float:
        return float(self._get("/v2/account")["equity"])

    def _headers(self) -> dict[str, str]:
        if not self._api_key or not self._secret_key:
            raise RuntimeError("ALPACA_API_KEY / ALPACA_SECRET_KEY not set; cannot call Alpaca")
        return {"APCA-API-KEY-ID": self._api_key, "APCA-API-SECRET-KEY": self._secret_key}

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


def live_money_blockers(store: EvidenceStore, *, hypothesis_id: str) -> list[str]:
    """Names of any unmet construction-time live gates (empty == a live broker is allowed)."""
    blockers: list[str] = []
    if os.environ.get(LIVE_MONEY_ENV) != "1":
        blockers.append("live_money_env")
    if not is_live_promoted(store, hypothesis_id):
        blockers.append("not_promoted")
    if not get_autotrade_enabled(store):
        blockers.append("kill_switch")
    return blockers


def build_live_broker(store: EvidenceStore, *, hypothesis_id: str) -> LiveAlpacaBroker:
    """Return a live-money broker iff every construction gate holds; else raise.

    This is the sole path to a live endpoint. Nothing in the autonomous loop calls
    it - it exists for a deliberate, human-driven promotion follow-through.
    """
    blockers = live_money_blockers(store, hypothesis_id=hypothesis_id)
    if blockers:
        logger.warning("live_broker_blocked", hypothesis_id=hypothesis_id, blockers=blockers)
        raise LiveMoneyDisabledError(f"live broker refused; unmet gates: {', '.join(blockers)}")
    return LiveAlpacaBroker(_authorization=_GRANT, hypothesis_id=hypothesis_id)
