"""FRED adapter — POC fixture-replay only.

Emits one FundamentalMetric per series with ``metric_name`` prefixed ``fred:``
(e.g. ``fred:GDP``). FactKind has ``ECONOMIC_INDICATOR`` reserved but no
concrete model is defined yet; reusing FundamentalMetric keeps the surface
consistent and lets the scorer treat macro series uniformly until a dedicated
``EconomicIndicator`` model lands (FF-0027).

The ``ticker`` field is repurposed for FRED requests: we accept either a
ticker symbol (used to map to the active series) or a series ID directly
(e.g. ``GDP``, ``CPIAUCSL``). Fixtures are keyed by series ID.

``observed_at`` discipline (ADR-0031): FRED's ``date`` field is the series'
*reference period* (e.g. GDP for the quarter ending 2025-12-31), not when
that value was actually published — GDP's advance estimate lands roughly a
month after quarter-end. Point-in-time correctness requires the publication
timestamp, so this provider uses ``realtime_start`` (FRED's standard
per-observation vintage field, present on every ``series/observations``
response) for ``observed_at``, and keeps ``date`` as the human-readable
``period``. A fact with no ``realtime_start`` is treated as malformed rather
than silently falling back to ``date`` — that fallback is exactly the bug
this rule exists to prevent.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from decimal import Decimal
from importlib.resources import files
from pathlib import Path
from typing import Any

from finforge_core.logging import get_logger
from finforge_core.models.facts import FundamentalMetric, utcnow

from finforge_providers._common import fixture_mode_active, http_get_json

logger = get_logger("providers.fred")

_FRED_URL = "https://api.stlouisfed.org/fred/series/observations"
_OBSERVATION_LIMIT = 12


def _fixture_path(series_id: str, endpoint: str) -> Path:
    base = files("finforge_providers").joinpath("fred").joinpath("fixtures")
    return Path(str(base.joinpath(f"{series_id.upper()}_{endpoint}.json")))


class FREDProvider:
    """Implements core.protocols.Provider.

    For FRED, the ``ticker`` argument is the FRED series ID (e.g. ``GDP``).
    """

    name = "fred"

    def fetch(self, ticker: str) -> list[FundamentalMetric]:
        payload = self._call("series", ticker)
        observations = payload["observations"]
        out: list[FundamentalMetric] = []
        for obs in observations:
            realtime_start = obs.get("realtime_start")
            if not realtime_start:
                raise ValueError(
                    f"FRED observation for {payload['series_id']} missing realtime_start "
                    "(the publication date) - cannot stamp observed_at without it. See ADR-0031."
                )
            published_at = datetime.fromisoformat(realtime_start)
            if published_at.tzinfo is None:
                published_at = published_at.replace(tzinfo=UTC)
            out.append(
                FundamentalMetric(
                    ticker=ticker.upper(),
                    source=f"{self.name}:series",
                    fetched_at=utcnow(),
                    observed_at=published_at,
                    metric_name=f"fred:{payload['series_id']}",
                    metric_value=Decimal(str(obs["value"])),
                    period=obs.get("period", obs["date"]),
                )
            )
        return out

    def _call(self, endpoint: str, series_id: str) -> dict[str, Any]:
        if fixture_mode_active():
            path = _fixture_path(series_id, endpoint)
            if not path.exists():
                raise FileNotFoundError(
                    f"Fixture missing for {series_id} {endpoint}: expected {path}."
                )
            return json.loads(path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]
        return self._live(series_id)

    def _live(self, series_id: str) -> dict[str, Any]:
        """Live FRED observations (FF-0027). Normalizes to the fixture shape."""
        key = os.environ.get("FRED_API_KEY")
        if not key:
            raise RuntimeError("FRED_API_KEY not set; cannot make live FRED call")
        raw = http_get_json(
            _FRED_URL,
            params={
                "series_id": series_id.upper(),
                "api_key": key,
                "file_type": "json",
                "sort_order": "desc",
                "limit": _OBSERVATION_LIMIT,
            },
        )
        logger.info("fred_call", series_id=series_id.upper())
        observations = [
            obs for obs in raw.get("observations", []) if obs.get("value") not in (".", None)
        ]
        return {"series_id": series_id.upper(), "observations": observations}
