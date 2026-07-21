"""Best-effort scraper connectors: extraction + fail-soft (T5)."""

from __future__ import annotations

import pytest
from finforge_core.enums import CatalystType
from finforge_core.protocols import Provider
from finforge_providers.index_events import IndexEventsProvider
from finforge_providers.index_events import client as iec
from finforge_providers.regulatory_events import RegulatoryEventsProvider


def test_protocol_compliance() -> None:
    a: Provider = IndexEventsProvider()
    b: Provider = RegulatoryEventsProvider()
    assert a.name == "index_events"
    assert b.name == "regulatory_events"


def test_index_extracts_ticker_and_effective_date() -> None:
    cats = IndexEventsProvider().discover()
    tickers = {c.ticker for c in cats}
    # S&P DJI fixture (ACME/GBX) + FTSE Russell fixture (INIT/UMBH) both parse; the
    # ftse_russell source now reads the LSEG index-notices listing (see URL test).
    assert {"ACME", "GBX", "INIT", "UMBH"} <= tickers
    acme = next(c for c in cats if c.ticker == "ACME")
    assert acme.catalyst_type is CatalystType.INDEX_INCLUSION
    assert acme.expected_date is not None and acme.expected_date.isoformat() == "2026-07-01"
    # The "no further changes" line has no ticker/date -> skipped, not fatal.
    init = next(c for c in cats if c.ticker == "INIT")
    assert init.catalyst_type is CatalystType.INDEX_INCLUSION
    assert init.expected_date is not None and init.expected_date.isoformat() == "2026-07-03"


def test_ftse_source_points_at_lseg_notices() -> None:
    # ftserussell.com/index-announcements moved to LSEG; the old URL 301s to a dead
    # lseg.com/.../indices-announcements (404). Pin the live index-notices listing so
    # a future silent move is caught by this test rather than a fail-soft empty sweep.
    assert (
        iec._SOURCES["ftse_russell"]
        == "https://www.lseg.com/en/ftse-russell/index-resources/notices"
    )


def test_sp_source_sends_browser_headers_others_send_plain_ua() -> None:
    # S&P returns 403 to a plain UA (Akamai bot-wall), so its source uses a realistic
    # desktop-Chrome UA + Accept headers; msci/ftse_russell serve a plain GET fine and
    # keep the simple finforge UA. (The browser headers do not defeat the JS challenge;
    # a live 403 still degrades fail-soft — see ADR-0020.)
    sp_headers = iec._source_headers("sp_dji")
    assert "Mozilla/5.0" in sp_headers["User-Agent"]
    assert "text/html" in sp_headers["Accept"]
    for source in ("msci", "ftse_russell"):
        assert iec._source_headers(source) == {"User-Agent": "finforge/0.1"}


def test_index_load_uses_per_source_headers(monkeypatch: pytest.MonkeyPatch) -> None:
    # The live path threads each source's headers into http_get_text. Assert sp_dji is
    # fetched with the browser UA and ftse_russell with the plain UA (no real network).
    monkeypatch.setenv("FINFORGE_FIXTURE_MODE", "0")
    seen: dict[str, dict[str, str]] = {}

    def fake_get(url: str, *, headers: dict[str, str], **kw: object) -> str:
        seen[url] = headers
        return "<html>no entries</html>"

    monkeypatch.setattr(iec, "http_get_text", fake_get)
    IndexEventsProvider().discover()
    assert "Mozilla/5.0" in seen[iec._SOURCES["sp_dji"]]["User-Agent"]
    assert seen[iec._SOURCES["ftse_russell"]] == {"User-Agent": "finforge/0.1"}


def test_index_fetch_filters_by_ticker() -> None:
    assert all(c.ticker == "ACME" for c in IndexEventsProvider().fetch("ACME"))
    assert IndexEventsProvider().fetch("ZZZZ") == []


def test_regulatory_resolves_company_and_tags_agency() -> None:
    cats = RegulatoryEventsProvider().discover()
    assert len(cats) == 1
    cat = cats[0]
    assert cat.ticker == "NVAX"
    assert cat.catalyst_type is CatalystType.REGULATORY_DECISION
    assert cat.notes is not None and "CHMP" in cat.notes  # agency token for the prior classifier


def test_scrapers_fail_soft_on_garbage(monkeypatch: pytest.MonkeyPatch) -> None:
    # A live fetch that returns unparseable junk yields [] (logged), never raises.
    monkeypatch.setenv("FINFORGE_FIXTURE_MODE", "0")
    monkeypatch.setattr(
        "finforge_providers.index_events.client.http_get_text",
        lambda url, **kw: "<html>totally unrelated markup with no entries</html>",
    )
    assert IndexEventsProvider().discover() == []


def test_scrapers_fail_soft_on_fetch_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINFORGE_FIXTURE_MODE", "0")

    def boom(url: str, **kw: object) -> str:
        raise ConnectionError("network down")

    monkeypatch.setattr("finforge_providers.regulatory_events.client.http_get_text", boom)
    # Every source errors -> empty, no exception escapes.
    assert RegulatoryEventsProvider().discover() == []
