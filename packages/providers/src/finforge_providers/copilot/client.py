"""Copilot adapter — POC fixture-replay only.

Wraps the Copilot Money MCP server. Emits FundamentalMetric facts representing
the user's net-worth time-series (``metric_name="net_worth"``). The
``ticker`` field is repurposed as the user / household identifier so the fact
envelope keys cleanly into the store.

Live MCP integration is MVP-scoped (FF-0031).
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

logger = get_logger("providers.copilot")


def _fixture_path(ticker: str, endpoint: str) -> Path:
    base = files("finforge_providers").joinpath("copilot").joinpath("fixtures")
    return Path(str(base.joinpath(f"{ticker.upper()}_{endpoint}.json")))


class CopilotProvider:
    """Implements core.protocols.Provider.

    The ``ticker`` argument acts as a household identifier (e.g. ``MNKD`` in
    the POC fixture) so that the underlying time-series can be stored using the
    same Fact envelope as everything else.
    """

    name = "copilot"

    def fetch(self, ticker: str) -> list[FundamentalMetric]:
        payload = self._call("net_worth", ticker)
        out: list[FundamentalMetric] = []
        for point in payload["series"]:
            obs_at = datetime.fromisoformat(point["observed_at"])
            if obs_at.tzinfo is None:
                obs_at = obs_at.replace(tzinfo=UTC)
            out.append(
                FundamentalMetric(
                    ticker=ticker.upper(),
                    source=f"{self.name}:net_worth",
                    fetched_at=utcnow(),
                    observed_at=obs_at,
                    metric_name="net_worth",
                    metric_value=Decimal(str(point["value"])),
                    period=point.get("period", point["observed_at"][:10]),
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
        # Live Copilot MCP integration deferred to MVP (FF-0031).
        raise NotImplementedError(
            "Live Copilot MCP fetch is MVP-scoped; use FINFORGE_FIXTURE_MODE=1 for POC."
        )
