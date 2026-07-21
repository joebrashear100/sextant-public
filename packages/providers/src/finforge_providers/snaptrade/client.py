"""SnapTrade adapter — POC fixture-replay only.

SnapTrade returns brokerage account positions, not market facts. The Provider
protocol expects per-ticker fetches, so ``fetch(ticker)`` returns the Quote
facts representing the latest mark for any matching position in the configured
demo account. Multi-position retrieval lives on ``fetch_holdings(account_id)``.

Live SnapTrade SDK integration is MVP-scoped (FF-0030).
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

logger = get_logger("providers.snaptrade")

_DEFAULT_ACCOUNT_ID = "demo-account"


def _fixture_path(account_id: str, endpoint: str) -> Path:
    base = files("finforge_providers").joinpath("snaptrade").joinpath("fixtures")
    return Path(str(base.joinpath(f"{account_id.upper()}_{endpoint}.json")))


class SnapTradeProvider:
    """Implements core.protocols.Provider.

    For SnapTrade, POC ``fetch(ticker)`` reads the demo-account holdings fixture
    and returns Quote facts for any matching ticker. This keeps the protocol
    contract intact while the richer ``fetch_holdings`` API exposes the
    multi-position view used by the portfolio package.
    """

    name = "snaptrade"

    def __init__(self, account_id: str = _DEFAULT_ACCOUNT_ID) -> None:
        self._account_id = account_id

    def fetch(self, ticker: str) -> list[Quote]:
        holdings = self.fetch_holdings(self._account_id)
        return [q for q in holdings if q.ticker == ticker.upper()]

    def fetch_holdings(self, account_id: str) -> list[Quote]:
        payload = self._call("holdings", account_id)
        observed_at = datetime.fromisoformat(payload["observed_at"])
        if observed_at.tzinfo is None:
            observed_at = observed_at.replace(tzinfo=UTC)
        out: list[Quote] = []
        for pos in payload["positions"]:
            out.append(
                Quote(
                    ticker=pos["ticker"].upper(),
                    source=f"{self.name}:holdings",
                    fetched_at=utcnow(),
                    observed_at=observed_at,
                    price=Decimal(str(pos["last_price"])),
                    currency=pos.get("currency", "USD"),
                    volume=int(pos["units"]),
                )
            )
        return out

    def _call(self, endpoint: str, account_id: str) -> dict[str, Any]:
        if fixture_mode_active():
            path = _fixture_path(account_id, endpoint)
            if not path.exists():
                raise FileNotFoundError(
                    f"Fixture missing for account {account_id} {endpoint}: expected {path}."
                )
            return json.loads(path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]
        # Live SnapTrade SDK integration deferred to MVP (FF-0030).
        raise NotImplementedError(
            "Live SnapTrade fetch is MVP-scoped; use FINFORGE_FIXTURE_MODE=1 for POC."
        )
