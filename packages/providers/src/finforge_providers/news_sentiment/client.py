"""News + sentiment connector — headlines with a sentiment score as ``NewsItem`` facts.

Richer signal for the meta machine (Phase 5): the judge and the scorecard's
mispricing / institutional-tailwind criteria are far better with a live news feed
(guidance cuts, deal chatter, analyst-day coverage) than without one. This provider
emits :class:`NewsItem` facts - headline, publisher, optional body/url, and an
optional sentiment in [-1, 1].

Transport follows the established provider contract exactly (see ``alpaca_quotes``):
fixture-replay first (``FINFORGE_FIXTURE_MODE=1`` reads
``fixtures/<TICKER>_news.json``), and a live path via the shared
``_common.http_get_json`` against an **env-configured** endpoint
(``FINFORGE_NEWS_API_URL``) - not a hardcoded vendor - so the same mapping works
against whichever news service (e.g. a self-hosted financial hub) is wired in, and
headless cron never depends on an interactive MCP session. Missing config or a dead
call is fail-soft: log and return ``[]``, never abort a sweep.

``observed_at`` is the item's published instant (stable), never ``utcnow()``, so the
``content_hash`` is idempotent and a daily re-pull dedups (same rule as every other
provider - see ADR-0020).
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from importlib.resources import files
from pathlib import Path
from typing import Any

from finforge_core.logging import get_logger
from finforge_core.models.facts import NewsItem, utcnow

from finforge_providers._common import fixture_mode_active, http_get_json

logger = get_logger("providers.news_sentiment")

_SOURCE = "news_sentiment:api"
_ENDPOINT_ENV = "FINFORGE_NEWS_API_URL"

# Alpaca transport (FINFORGE_NEWS_TRANSPORT=alpaca): the News API ships with the
# Alpaca keys the loop already holds for quotes/broker, so live headlines cost no
# new vendor. Payload is normalized to the generic {"articles": [...]} shape so
# the NewsItem mapping stays transport-agnostic.
_TRANSPORT_ENV = "FINFORGE_NEWS_TRANSPORT"
_ALPACA_NEWS_URL = "https://data.alpaca.markets/v1beta1/news"
_ALPACA_NEWS_LIMIT = 50


def _fixture_path(ticker: str) -> Path:
    base = files("finforge_providers").joinpath("news_sentiment").joinpath("fixtures")
    return Path(str(base.joinpath(f"{ticker.upper()}_news.json")))


def _parse_published(raw: object) -> datetime:
    """observed_at from the item's published instant (stable idempotency key).

    Falls back to now (fail-soft) when the timestamp is missing/unparseable so the
    fact still validates rather than dropping the whole item.
    """
    if isinstance(raw, str) and raw:
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return utcnow()
    return utcnow()


class NewsSentimentProvider:
    """Implements core.protocols.Provider; emits ``NewsItem`` facts."""

    name = "news_sentiment"

    def fetch(self, ticker: str) -> list[NewsItem]:
        """News items for ``ticker``. Fail-soft: missing config/network -> ``[]``."""
        try:
            payload = self._payload(ticker)
        except Exception as exc:  # missing endpoint / network — never abort a sweep
            logger.warning("news_fetch_failed", ticker=ticker.upper(), error=str(exc))
            return []
        items = [
            item
            for raw in payload.get("articles", [])
            if isinstance(raw, dict) and (item := self._news_from_raw(ticker, raw)) is not None
        ]
        logger.info("news_fetched", ticker=ticker.upper(), count=len(items))
        return items

    def _news_from_raw(self, ticker: str, raw: dict[str, Any]) -> NewsItem | None:
        """Map one article dict to a ``NewsItem``, or None if it has no headline."""
        headline = raw.get("headline") or raw.get("title")
        publisher = raw.get("publisher") or raw.get("source")
        if not headline or not publisher:
            return None
        sentiment = raw.get("sentiment")
        return NewsItem(
            ticker=ticker.upper(),
            source=_SOURCE,
            fetched_at=utcnow(),
            observed_at=_parse_published(raw.get("published_at") or raw.get("datetime")),
            headline=str(headline),
            body=raw.get("summary") or raw.get("body"),
            url=raw.get("url"),
            publisher=str(publisher),
            sentiment=float(sentiment) if isinstance(sentiment, int | float) else None,
        )

    def _payload(self, ticker: str) -> dict[str, Any]:
        if fixture_mode_active():
            path = _fixture_path(ticker)
            if not path.exists():
                raise FileNotFoundError(f"Fixture missing for {ticker} news: {path}.")
            data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
            return data
        if os.environ.get(_TRANSPORT_ENV, "") == "alpaca":
            return self._alpaca_payload(ticker)
        base_url = os.environ.get(_ENDPOINT_ENV, "")
        if not base_url:
            raise RuntimeError(f"{_ENDPOINT_ENV} not set; cannot fetch live news")
        raw = http_get_json(base_url, params={"symbol": ticker.upper()})
        if not isinstance(raw, dict):
            raise RuntimeError(f"unexpected news payload for {ticker.upper()}")
        return raw

    def _alpaca_payload(self, ticker: str) -> dict[str, Any]:
        """Fetch Alpaca News and normalize to the generic {"articles": [...]} shape."""
        raw = http_get_json(
            _ALPACA_NEWS_URL,
            params={"symbols": ticker.upper(), "limit": _ALPACA_NEWS_LIMIT},
            headers=self._alpaca_headers(),
        )
        if not isinstance(raw, dict):
            raise RuntimeError(f"unexpected Alpaca news payload for {ticker.upper()}")
        articles = [
            {
                "headline": item.get("headline"),
                "publisher": item.get("source") or "alpaca",
                "published_at": item.get("created_at"),
                "summary": item.get("summary") or None,
                "url": item.get("url"),
                # Alpaca carries no sentiment score; the judge reads the headline.
            }
            for item in raw.get("news", [])
            if isinstance(item, dict)
        ]
        return {"articles": articles}

    @staticmethod
    def _alpaca_headers() -> dict[str, str]:
        api_key = os.environ.get("ALPACA_API_KEY", "")
        secret_key = os.environ.get("ALPACA_SECRET_KEY", "")
        if not api_key or not secret_key:
            raise RuntimeError("ALPACA_API_KEY / ALPACA_SECRET_KEY not set; cannot fetch news")
        return {"APCA-API-KEY-ID": api_key, "APCA-API-SECRET-KEY": secret_key}
