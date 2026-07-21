"""OpenBB adapter — POC fixture-replay only.

Emits a Quote and a FundamentalMetric (PE ratio) per fetch. Live OpenBB SDK
integration is MVP-scoped (FF-0026) — for now, fixture mode is required.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from importlib.resources import files
from pathlib import Path
from typing import Any

from finforge_core.logging import get_logger
from finforge_core.models.facts import Fact, FundamentalMetric, Quote, utcnow

from finforge_providers._common import fixture_mode_active

logger = get_logger("providers.openbb")


def _fixture_path(ticker: str, endpoint: str) -> Path:
    base = files("finforge_providers").joinpath("openbb").joinpath("fixtures")
    return Path(str(base.joinpath(f"{ticker.upper()}_{endpoint}.json")))


class OpenBBProvider:
    """Implements core.protocols.Provider."""

    name = "openbb"

    def fetch(self, ticker: str) -> Sequence[Fact]:
        payload = self._call("snapshot", ticker)
        observed_at = datetime.fromisoformat(payload["observed_at"])
        if observed_at.tzinfo is None:
            observed_at = observed_at.replace(tzinfo=UTC)

        quote = Quote(
            ticker=ticker.upper(),
            source=f"{self.name}:quote",
            fetched_at=utcnow(),
            observed_at=observed_at,
            price=Decimal(str(payload["price"])),
            currency=payload.get("currency", "USD"),
        )
        pe = FundamentalMetric(
            ticker=ticker.upper(),
            source=f"{self.name}:fundamentals",
            fetched_at=utcnow(),
            observed_at=observed_at,
            metric_name="pe_ratio",
            metric_value=Decimal(str(payload["pe_ratio"])),
            period=payload.get("period", "TTM"),
        )
        return [quote, pe]

    def _call(self, endpoint: str, ticker: str) -> dict[str, Any]:
        if fixture_mode_active():
            path = _fixture_path(ticker, endpoint)
            if not path.exists():
                raise FileNotFoundError(
                    f"Fixture missing for {ticker} {endpoint}: expected {path}."
                )
            return json.loads(path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]
        # Live OpenBB SDK call deferred to MVP (FF-0026).
        raise NotImplementedError(
            "Live OpenBB fetch is MVP-scoped; use FINFORGE_FIXTURE_MODE=1 for POC."
        )
