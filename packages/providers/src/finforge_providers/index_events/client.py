"""Index inclusion/reconstitution connector — best-effort scraper (T5).

Index additions (S&P Dow Jones, MSCI, FTSE Russell) have **no free structured
API**, so this is a deliberately *best-effort* scraper over the providers'
public announcement pages. Per the user's choice (scrape now), it is built
fail-soft and documented as fragile in ``docs/blocked-register.md``:

* a fetch error or a layout change makes a source return ``[]`` (logged), never
  a crash that would take down the autotrade loop;
* each entry is parsed in isolation; a malformed entry is skipped, not fatal.

Index announcements embed the ticker directly (``(NASDAQ: ABCD)``) and an
effective date, so no name->ticker guess is needed; entries without both are
skipped.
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

logger = get_logger("providers.index_events")

# source -> public announcement listing URL (scraped best-effort).
#
# ftse_russell moved from ftserussell.com to LSEG: the old
# ``ftserussell.com/index-announcements`` now 301s to a dead
# ``lseg.com/.../indices-announcements`` (404). The live index-notices listing is
# ``lseg.com/en/ftse-russell/index-resources/notices`` (verified 200), so the URL
# is updated in lockstep with the shipped fixture.
#
# sp_dji returns 403 to any non-browser client (Akamai bot-wall; a JS/cookie
# challenge a plain HTTP GET cannot satisfy). We send a realistic browser
# User-Agent + Accept headers for it anyway (see ``_source_headers``) as the
# correct best-effort, but a live 403 stays fail-soft (logged, yields ``[]``) —
# it is documented as still-blocked in ADR-0020 rather than claimed fixed.
_SOURCES: dict[str, str] = {
    "sp_dji": "https://www.spglobal.com/spdji/en/index-announcements/",
    "msci": "https://www.msci.com/our-solutions/indexes/index-review",
    "ftse_russell": "https://www.lseg.com/en/ftse-russell/index-resources/notices",
}

# Default UA for sources that serve a plain GET fine (msci, ftse_russell).
_DEFAULT_UA = "finforge/0.1"

# A realistic desktop-Chrome header set, sent only to sources that reject the
# default UA outright (sp_dji). It does not defeat the Akamai JS challenge, but
# it is the right thing to try before giving up fail-soft.
_BROWSER_HEADERS: dict[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "image/avif,image/webp,*/*;q=0.8"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

# Per-source request headers. Sources not listed here fall back to the plain UA.
_SOURCE_HEADERS: dict[str, dict[str, str]] = {
    "sp_dji": _BROWSER_HEADERS,
}


def _source_headers(source: str) -> dict[str, str]:
    """Headers for a source: a browser set where the site demands it, else the UA."""
    return _SOURCE_HEADERS.get(source, {"User-Agent": _DEFAULT_UA})

_TICKER_RE = re.compile(r"\(([A-Za-z .]+):\s*([A-Z][A-Z.]{0,5})\)")
_DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")
_ADD_HINT = re.compile(r"\b(add|join|inclu)", re.IGNORECASE)


def _fixture_path(source: str) -> Path:
    base = files("finforge_providers").joinpath("index_events").joinpath("fixtures")
    return Path(str(base.joinpath(f"{source}.html")))


class IndexEventsProvider:
    """Implements core.protocols.Provider; emits INDEX_INCLUSION ``Catalyst`` facts."""

    name = "index_events"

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
                logger.info("index_fixture_missing", source=source)
                return None
            return path.read_text(encoding="utf-8")
        try:
            return http_get_text(_SOURCES[source], headers=_source_headers(source))
        except Exception as exc:  # fail-soft by design
            logger.warning("index_fetch_failed", source=source, error=str(exc))
            return None

    def _parse(self, source: str, text: str) -> list[Catalyst]:
        out: list[Catalyst] = []
        for line in text.splitlines():
            if not _ADD_HINT.search(line):
                continue
            try:
                cat = self._parse_line(source, line)
            except Exception as exc:  # skip a bad entry, never crash
                logger.warning("index_parse_skip", source=source, error=str(exc))
                continue
            if cat is not None:
                out.append(cat)
        return out

    def _parse_line(self, source: str, line: str) -> Catalyst | None:
        tm = _TICKER_RE.search(line)
        dm = _DATE_RE.search(line)
        if tm is None or dm is None:
            return None
        ticker = tm.group(2).upper()
        eff = date.fromisoformat(dm.group(1))
        return Catalyst(
            ticker=ticker,
            source=f"{self.name}:{source}",
            fetched_at=utcnow(),
            observed_at=utcnow(),
            catalyst_type=CatalystType.INDEX_INCLUSION,
            expected_date=eff,
            binary=True,
            notes=f"confirmed addition — {line.strip()[:160]}",
        )
