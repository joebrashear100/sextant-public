"""Non-FDA regulatory-decision connector — best-effort scraper (T5).

Forward regulatory binaries outside the FDA — FERC, NRC, FAA, EMA (CHMP), MHLW
(PMDA) — have **no free structured API**, so this is a deliberately best-effort
scraper over each agency's public listing. Built fail-soft and documented as
fragile in ``docs/blocked-register.md``:

* a fetch error or layout change -> ``[]`` (logged), never a crash;
* each entry parsed in isolation; a malformed/unresolved entry is skipped.

Agency listings name a company/product, not a ticker, so a small curated
``_COMPANY_TICKERS`` map drives resolution; unresolved mentions are skipped. The
agency token is written into the catalyst notes so the regulatory prior can
classify it (see ``derivation._REGULATORY_RULES``).
"""

from __future__ import annotations

import re
from datetime import date
from importlib.resources import files
from pathlib import Path

from finforge_core.enums import CatalystType
from finforge_core.logging import get_logger
from finforge_core.models.facts import Catalyst, utcnow

from finforge_providers._common import fixture_mode_active, http_get_text

logger = get_logger("providers.regulatory_events")

# source -> (public listing URL, agency token written into notes).
_SOURCES: dict[str, tuple[str, str]] = {
    "ema": ("https://www.ema.europa.eu/en/news", "CHMP"),
    "ferc": ("https://elibrary.ferc.gov/eLibrary/search", "FERC"),
    "nrc": ("https://www.nrc.gov/reading-rm/doc-collections/news/", "NRC"),
    "faa": ("https://www.faa.gov/newsroom", "FAA"),
    "mhlw": ("https://www.mhlw.go.jp/english/", "MHLW"),
}

# Curated company-name (lowercased) -> ticker. Small and explicit; extend as the
# watchlist grows. Unresolved mentions are skipped (logged), never guessed.
_COMPANY_TICKERS: dict[str, str] = {
    "novavax": "NVAX",
    "moderna": "MRNA",
    "biontech": "BNTX",
    "vertex": "VRTX",
}

_DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")
_DECISION_HINT = re.compile(r"\b(opinion|approv|decision|order|recommend|grant)", re.IGNORECASE)


def _fixture_path(source: str) -> Path:
    base = files("finforge_providers").joinpath("regulatory_events").joinpath("fixtures")
    return Path(str(base.joinpath(f"{source}.html")))


class RegulatoryEventsProvider:
    """Implements core.protocols.Provider; emits REGULATORY_DECISION ``Catalyst`` facts."""

    name = "regulatory_events"

    def fetch(self, ticker: str) -> list[Catalyst]:
        return [c for c in self.discover() if c.ticker == ticker.upper()]

    def discover(self) -> list[Catalyst]:
        out: list[Catalyst] = []
        for source in _SOURCES:
            out.extend(self._scrape(source))
        return out

    def _scrape(self, source: str) -> list[Catalyst]:
        text = self._load(source)
        if text is None:
            return []
        return self._parse(source, text)

    def _load(self, source: str) -> str | None:
        if fixture_mode_active():
            path = _fixture_path(source)
            if not path.exists():
                logger.info("regulatory_fixture_missing", source=source)
                return None
            return path.read_text(encoding="utf-8")
        url, _agency = _SOURCES[source]
        try:
            return http_get_text(url, headers={"User-Agent": "finforge/0.1"})
        except Exception as exc:  # fail-soft by design
            logger.warning("regulatory_fetch_failed", source=source, error=str(exc))
            return None

    def _parse(self, source: str, text: str) -> list[Catalyst]:
        _url, agency = _SOURCES[source]
        out: list[Catalyst] = []
        for line in text.splitlines():
            if not _DECISION_HINT.search(line):
                continue
            try:
                cat = self._parse_line(source, agency, line)
            except Exception as exc:  # skip a bad entry, never crash
                logger.warning("regulatory_parse_skip", source=source, error=str(exc))
                continue
            if cat is not None:
                out.append(cat)
        return out

    def _parse_line(self, source: str, agency: str, line: str) -> Catalyst | None:
        low = line.lower()
        ticker = next((t for name, t in _COMPANY_TICKERS.items() if name in low), None)
        dm = _DATE_RE.search(line)
        if ticker is None or dm is None:
            return None
        when = date.fromisoformat(dm.group(1))
        return Catalyst(
            ticker=ticker,
            source=f"{self.name}:{source}",
            fetched_at=utcnow(),
            observed_at=utcnow(),
            catalyst_type=CatalystType.REGULATORY_DECISION,
            expected_date=when,
            binary=True,
            notes=f"~ {agency}: {line.strip()[:160]}",
        )
