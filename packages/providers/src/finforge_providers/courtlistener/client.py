"""CourtListener connector — court-ruling / antitrust catalysts (T4).

Surfaces pending litigation that resolves into a binary ruling (an antitrust
challenge to a deal, a patent verdict, an appellate decision) via the free
CourtListener REST v4 search API. Each docket is mapped to a ``Catalyst`` for the
ANTITRUST_COURT track.

Two honest limits, both consistent with the repo's "documented, not faked"
stance:

* **Party -> ticker** needs a resolver. CourtListener keys on case parties, not
  tickers, so a small curated ``_TICKER_PARTIES`` map drives ``fetch(ticker)``;
  an unmapped ticker yields nothing (logged), never a guess.
* **Forward dates** are rarely in the docket, so ``expected_date`` is a
  clearly-marked estimate (filed + horizon, note prefixed ``~``).
"""

from __future__ import annotations

import json
import os
from datetime import UTC, date, datetime, timedelta
from importlib.resources import files
from pathlib import Path
from typing import Any

from finforge_core.enums import CatalystType
from finforge_core.logging import get_logger
from finforge_core.models.facts import Catalyst, utcnow

from finforge_providers._common import fixture_mode_active, http_get_json

logger = get_logger("providers.courtlistener")

_SEARCH_URL = "https://www.courtlistener.com/api/rest/v4/search/"
_RULING_HORIZON_DAYS = 180

# Curated party -> ticker seed. Intentionally small and explicit; extend as the
# watchlist grows (a real resolver is FF-0144-style follow-up). Keys are tickers;
# values are lowercased party-name search terms.
_TICKER_PARTIES: dict[str, tuple[str, ...]] = {
    "MNKD": ("mannkind",),
    "GOOGL": ("google", "alphabet"),
    "ABNB": ("airbnb",),
}
_PARTY_TO_TICKER: dict[str, str] = {
    party: ticker for ticker, parties in _TICKER_PARTIES.items() for party in parties
}

_ANTITRUST_HINTS = ("ftc", "antitrust", "doj", "department of justice", "sherman", "clayton")


def _fixture_path(name: str) -> Path:
    base = files("finforge_providers").joinpath("courtlistener").joinpath("fixtures")
    return Path(str(base.joinpath(f"{name}.json")))


def _classify(case_name: str, court: str) -> CatalystType:
    blob = f"{case_name} {court}".lower()
    if any(h in blob for h in _ANTITRUST_HINTS):
        return CatalystType.ANTITRUST_DECISION
    return CatalystType.COURT_RULING


class CourtListenerProvider:
    """Implements core.protocols.Provider; emits ``Catalyst`` facts."""

    name = "courtlistener"

    def discover(self) -> list[Catalyst]:
        """Cross-issuer discovery across every curated party→ticker mapping.

        CourtListener keys on case parties, not tickers, so the universe is the
        curated ``_TICKER_PARTIES`` map; each mapped ticker is fetched and the
        catalysts concatenated. A single ticker failing is logged and skipped so
        one bad docket never sinks the whole sweep.
        """
        out: list[Catalyst] = []
        for ticker in sorted(_TICKER_PARTIES):
            try:
                out.extend(self.fetch(ticker))
            except Exception as exc:  # pragma: no cover - per-ticker fail-soft
                logger.info("courtlistener_discover_skip", ticker=ticker, error=str(exc))
        return out

    def fetch(self, ticker: str) -> list[Catalyst]:
        parties = _TICKER_PARTIES.get(ticker.upper())
        if not parties:
            logger.info("courtlistener_unmapped_ticker", ticker=ticker.upper())
            return []
        results = self._call(ticker)
        out: list[Catalyst] = []
        for r in results:
            filed = _as_date(r.get("dateFiled") or r.get("date_filed") or "")
            if filed is None:
                continue
            ctype = _classify(r.get("caseName", ""), r.get("court", ""))
            out.append(
                Catalyst(
                    ticker=ticker.upper(),
                    source=f"{self.name}:search",
                    fetched_at=utcnow(),
                    observed_at=datetime.combine(filed, datetime.min.time(), tzinfo=UTC),
                    catalyst_type=ctype,
                    expected_date=filed + timedelta(days=_RULING_HORIZON_DAYS),
                    binary=True,
                    notes=f"~ {r.get('caseName', 'docket')} ({r.get('court', '')})".strip(),
                )
            )
        return out

    def _call(self, ticker: str) -> list[dict[str, Any]]:
        if fixture_mode_active():
            path = _fixture_path(f"{ticker.upper()}_search")
            if not path.exists():
                raise FileNotFoundError(f"Fixture missing for {ticker} search: {path}.")
            return json.loads(path.read_text(encoding="utf-8"))["results"]  # type: ignore[no-any-return]
        return self._live_search(ticker)

    def _live_search(self, ticker: str) -> list[dict[str, Any]]:
        parties = _TICKER_PARTIES[ticker.upper()]
        headers: dict[str, str] = {"User-Agent": "finforge/0.1"}
        token = os.environ.get("COURTLISTENER_TOKEN")
        if token:
            headers["Authorization"] = f"Token {token}"
        raw = http_get_json(
            _SEARCH_URL,
            params={"q": " OR ".join(parties), "type": "r", "order_by": "dateFiled desc"},
            headers=headers,
        )
        results: list[dict[str, Any]] = list(raw.get("results", []))
        logger.info("courtlistener_search", ticker=ticker.upper(), n=len(results))
        return results


def _as_date(value: str) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None
