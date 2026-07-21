"""Analyst-action connector — rating/price-target changes as ``AnalystAction`` facts.

Sell-side actions (initiations, upgrades/downgrades, price-target moves) are direct
inputs to the scorecard's precedent and institutional-tailwind criteria, and a
useful mispricing tell. This provider emits :class:`AnalystAction` facts.

Same contract as ``news_sentiment`` (Phase 5): fixture-replay first
(``fixtures/<TICKER>_analyst.json``); live via ``_common.http_get_json`` against an
env-configured endpoint (``FINFORGE_ANALYST_API_URL``); fail-soft; ``observed_at``
from the action's date (stable idempotency key). The ``action`` value is normalized
to the ``AnalystAction`` literal set; an unmappable action drops just that row.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from importlib.resources import files
from pathlib import Path
from typing import Any

from finforge_core.logging import get_logger
from finforge_core.models.facts import AnalystAction, utcnow

from finforge_providers._common import fixture_mode_active, http_get_json

logger = get_logger("providers.analyst_actions")

_SOURCE = "analyst_actions:api"
_ENDPOINT_ENV = "FINFORGE_ANALYST_API_URL"
_ACTIONS = frozenset({"initiate", "upgrade", "downgrade", "reiterate", "discontinue"})


def _fixture_path(ticker: str) -> Path:
    base = files("finforge_providers").joinpath("analyst_actions").joinpath("fixtures")
    return Path(str(base.joinpath(f"{ticker.upper()}_analyst.json")))


def _action_day(raw: object) -> datetime:
    """observed_at as the action DAY at midnight UTC — stable across re-pulls."""
    if isinstance(raw, str) and len(raw) >= 10:
        try:
            d = date.fromisoformat(raw[:10])
            return datetime(d.year, d.month, d.day, tzinfo=UTC)
        except ValueError:
            return utcnow()
    return utcnow()


def _decimal_or_none(raw: object) -> Decimal | None:
    if raw is None:
        return None
    try:
        return Decimal(str(raw))
    except (InvalidOperation, ValueError):
        return None


class AnalystActionsProvider:
    """Implements core.protocols.Provider; emits ``AnalystAction`` facts."""

    name = "analyst_actions"

    def fetch(self, ticker: str) -> list[AnalystAction]:
        """Analyst actions for ``ticker``. Fail-soft: missing config/network -> ``[]``."""
        try:
            payload = self._payload(ticker)
        except Exception as exc:  # missing endpoint / network — never abort a sweep
            logger.warning("analyst_fetch_failed", ticker=ticker.upper(), error=str(exc))
            return []
        actions = [
            fact
            for raw in payload.get("actions", [])
            if isinstance(raw, dict) and (fact := self._action_from_raw(ticker, raw)) is not None
        ]
        logger.info("analyst_fetched", ticker=ticker.upper(), count=len(actions))
        return actions

    def _action_from_raw(self, ticker: str, raw: dict[str, Any]) -> AnalystAction | None:
        """Map one action dict to an ``AnalystAction``, or None if unusable."""
        firm = raw.get("firm")
        action = str(raw.get("action") or "").lower()
        if not firm or action not in _ACTIONS:
            return None
        return AnalystAction(
            ticker=ticker.upper(),
            source=_SOURCE,
            fetched_at=utcnow(),
            observed_at=_action_day(raw.get("date")),
            firm=str(firm),
            analyst_name=raw.get("analyst_name"),
            action=action,  # validated against _ACTIONS above
            new_rating=raw.get("new_rating"),
            old_rating=raw.get("old_rating"),
            new_price_target=_decimal_or_none(raw.get("new_price_target")),
            old_price_target=_decimal_or_none(raw.get("old_price_target")),
        )

    def _payload(self, ticker: str) -> dict[str, Any]:
        if fixture_mode_active():
            path = _fixture_path(ticker)
            if not path.exists():
                raise FileNotFoundError(f"Fixture missing for {ticker} analyst: {path}.")
            data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
            return data
        base_url = os.environ.get(_ENDPOINT_ENV, "")
        if not base_url:
            raise RuntimeError(f"{_ENDPOINT_ENV} not set; cannot fetch live analyst actions")
        raw = http_get_json(base_url, params={"symbol": ticker.upper()})
        if not isinstance(raw, dict):
            raise RuntimeError(f"unexpected analyst payload for {ticker.upper()}")
        return raw
