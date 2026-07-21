"""Alpaca market-data quote connector — the per-ticker price/volume evidence feed.

Autopilot's per-ticker evidence pull needs a latest ``Quote`` (price + volume) so
the structural floor (cash/share ÷ price) and the liquidity picture can be earned
from hard data. That quote came from ``yfinance`` (unofficial, rate-limited, and
flaky). Alpaca's market-data API is already paid for (the paper broker uses the
same keys) and its IEX feed is more than adequate for this low-frequency,
once-a-cycle evidence read — so quotes move here.

``fetch(ticker)`` reads the Alpaca **snapshot** endpoint
(``GET /v2/stocks/{symbol}/snapshot?feed=iex``) and emits a single
:class:`Quote` from ``latestTrade.p`` (price) and ``dailyBar.v`` (volume). The
data-API client is a *minimal duplicate* of
``finforge_orchestration.brokers.alpaca_read`` (same ``DATA_BASE_URL``, same
``/v2/stocks/...`` shape, same ``APCA-API-*`` auth): the import-linter forbids a
provider importing ``finforge_orchestration`` (providers are independent leaves,
ADR-0001), so the handful of lines are copied rather than imported.

``observed_at`` is stamped from the **trade day** (``latestTrade.t`` truncated to
midnight UTC), never ``utcnow()``. ``content_hash`` includes ``observed_at`` but
excludes ``fetched_at``, so a ``utcnow()`` stamp — or even the full sub-second
``latestTrade.t``, which moves on every trade — would change the hash on every
re-fetch, re-inserting the same quote each cron cycle and bloating the store. The
trade day is the stable key: one quote per ticker per trading day, so a daily
re-ingest dedups (see ADR-0020 and the idempotence test). This is the same
observed_at-idempotence fix just applied to the insider_transactions provider.

Fixture-replay-first (``FINFORGE_FIXTURE_MODE=1``) exactly like the ``fundamentals``
and ``yfinance`` adapters, so CI never touches the network.

Fail-soft throughout: missing keys, a dead network call, or an unknown symbol
(no ``latestTrade.p``) logs a warning and returns ``[]`` — never aborting a sweep.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, date, datetime
from decimal import Decimal
from importlib.resources import files
from pathlib import Path
from typing import Any

from finforge_core.logging import get_logger
from finforge_core.models.facts import Quote, utcnow

from finforge_providers._common import fixture_mode_active, http_get_json

logger = get_logger("providers.alpaca_quotes")

# Alpaca market-data host + endpoint — duplicated from
# orchestration.brokers.alpaca_read (independence contract forbids importing it).
# Kept byte-identical so the provider and the reconciler read the same feed.
_DATA_BASE_URL = "https://data.alpaca.markets"
_SNAPSHOT_URL = _DATA_BASE_URL + "/v2/stocks/{symbol}/snapshot"
_FEED = "iex"

_SOURCE = "alpaca_quotes:iex"


def _fixture_path(ticker: str) -> Path:
    base = files("finforge_providers").joinpath("alpaca_quotes").joinpath("fixtures")
    return Path(str(base.joinpath(f"{ticker.upper()}_snapshot.json")))


def _trade_day(latest_trade: dict[str, Any]) -> datetime:
    """observed_at as the trade day at midnight UTC — the stable idempotency key.

    ``latestTrade.t`` is an RFC-3339 timestamp with nanosecond precision that moves
    on every trade; using it whole would break re-ingestion idempotence (see the
    module docstring). We take only the date part (first 10 chars, ``YYYY-MM-DD``)
    so the same trading day always yields the same ``observed_at``. A missing or
    unparseable timestamp falls back to today's UTC date so the fact still
    validates (fail-soft), which is why the value is derived here rather than
    asserted upstream.
    """
    raw = latest_trade.get("t")
    if isinstance(raw, str) and len(raw) >= 10:
        try:
            day = date.fromisoformat(raw[:10])
        except ValueError:
            day = utcnow().date()
    else:
        day = utcnow().date()
    return datetime(day.year, day.month, day.day, tzinfo=UTC)


class AlpacaQuotesProvider:
    """Implements core.protocols.Provider; emits ``Quote`` facts from Alpaca IEX."""

    name = "alpaca_quotes"

    def fetch(self, ticker: str) -> list[Quote]:
        """One latest ``Quote`` (price + volume) for ``ticker`` from the snapshot.

        Fail-soft: missing keys / network error / unknown symbol -> ``[]`` (logged).
        """
        try:
            snapshot = self._snapshot(ticker)
        except Exception as exc:  # missing keys / network — never abort a sweep
            logger.warning("alpaca_quote_failed", ticker=ticker.upper(), error=str(exc))
            return []

        quote = self._quote_from_snapshot(ticker, snapshot)
        if quote is None:  # unknown symbol / no recent trade — nothing to emit
            logger.warning("alpaca_quote_no_trade", ticker=ticker.upper())
            return []
        logger.info(
            "alpaca_quote", ticker=ticker.upper(), has_volume=quote.volume is not None
        )
        return [quote]

    def _quote_from_snapshot(self, ticker: str, snapshot: dict[str, Any]) -> Quote | None:
        """Build a ``Quote`` from one snapshot payload, or ``None`` if no trade.

        Split out from ``fetch`` (transport) so the parse branches — no trade,
        absent volume — are unit-testable without a fixture, mirroring the
        insider provider's ``_parse_filing`` seam.
        """
        latest_trade = snapshot.get("latestTrade")
        if not isinstance(latest_trade, dict) or latest_trade.get("p") is None:
            return None

        daily_bar = snapshot.get("dailyBar")
        volume = None
        if isinstance(daily_bar, dict) and daily_bar.get("v") is not None:
            try:
                volume = int(daily_bar["v"])
            except (TypeError, ValueError):
                volume = None

        return Quote(
            ticker=ticker.upper(),
            source=_SOURCE,
            fetched_at=utcnow(),
            # observed_at is the trade DAY (not utcnow(), not the sub-second trade
            # time): keeps daily re-ingestion idempotent — see the module docstring.
            observed_at=_trade_day(latest_trade),
            price=Decimal(str(latest_trade["p"])),
            volume=volume,
        )

    # -- transport (fixture-first; live mirrors alpaca_read) ----------------

    def _snapshot(self, ticker: str) -> dict[str, Any]:
        if fixture_mode_active():
            path = _fixture_path(ticker)
            if not path.exists():
                raise FileNotFoundError(f"Fixture missing for {ticker} snapshot: {path}.")
            payload: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
            return payload
        return self._live_snapshot(ticker)

    def _live_snapshot(self, ticker: str) -> dict[str, Any]:
        raw = http_get_json(
            _SNAPSHOT_URL.format(symbol=ticker.upper()),
            params={"feed": _FEED},
            headers=self._headers(),
        )
        if not isinstance(raw, dict):
            raise RuntimeError(f"unexpected snapshot payload for {ticker.upper()}")
        return raw

    @staticmethod
    def _headers() -> dict[str, str]:
        api_key = os.environ.get("ALPACA_API_KEY", "")
        secret_key = os.environ.get("ALPACA_SECRET_KEY", "")
        if not api_key or not secret_key:
            raise RuntimeError("ALPACA_API_KEY / ALPACA_SECRET_KEY not set; cannot call Alpaca")
        return {
            "APCA-API-KEY-ID": api_key,
            "APCA-API-SECRET-KEY": secret_key,
        }
