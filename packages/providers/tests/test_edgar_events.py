"""edgar_events connector: fixture classification + mocked live paths (T3)."""

from __future__ import annotations

import pytest
from finforge_core.enums import CatalystType
from finforge_core.protocols import Provider
from finforge_providers.edgar_events import EdgarEventsProvider


def test_protocol_compliance() -> None:
    p: Provider = EdgarEventsProvider()
    assert p.name == "edgar_events"


def test_fetch_classifies_event_filings() -> None:
    facts = EdgarEventsProvider().fetch("DEAL")
    types = {f.catalyst_type for f in facts}
    # The merger 8-K (1.01), tender SC TO-T, spinoff 10-12B, bankruptcy 8-K (1.03)
    # all map; the earnings 8-K (Item 2.02) does not.
    assert types == {
        CatalystType.MERGER_CLOSE,
        CatalystType.TENDER_OFFER,
        CatalystType.SPINOFF,
        CatalystType.BANKRUPTCY_EMERGENCE,
    }
    assert all(f.binary for f in facts)
    assert all(f.source == "edgar_events:submissions" for f in facts)
    merger = next(f for f in facts if f.catalyst_type is CatalystType.MERGER_CLOSE)
    # expected_date is the filed date (2026-06-15) + the 120d merger horizon, marked "~".
    assert merger.expected_date is not None and merger.expected_date.year == 2026
    assert merger.notes is not None and merger.notes.startswith("~")


def test_non_event_filings_excluded() -> None:
    # The fixture has 5 filings; the earnings 8-K (Item 2.02) is not an event -> 4 map.
    facts = EdgarEventsProvider().fetch("DEAL")
    assert len(facts) == 4


def _fake_get(submissions: dict[str, object]):  # type: ignore[no-untyped-def]
    def get(url: str, *, params=None, headers=None, timeout: float = 10.0):  # type: ignore[no-untyped-def]
        if "company_tickers" in url:
            return {"0": {"cik_str": 67983, "ticker": "MNKD", "title": "MannKind"}}
        return submissions

    return get


def test_live_submissions_classifies(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINFORGE_FIXTURE_MODE", "0")
    submissions = {
        "filings": {
            "recent": {
                "form": ["8-K", "10-Q"],
                "accessionNumber": ["0000067983-26-000001", "x"],
                "filingDate": ["2026-06-01", "2026-05-01"],
                "items": ["1.01,9.01", ""],
            }
        }
    }
    monkeypatch.setattr(
        "finforge_providers.edgar_events.client.http_get_json", _fake_get(submissions)
    )
    facts = EdgarEventsProvider().fetch("MNKD")
    assert len(facts) == 1
    assert facts[0].catalyst_type is CatalystType.MERGER_CLOSE


def test_discover_resolves_cik_to_ticker(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINFORGE_FIXTURE_MODE", "1")  # FTS hits come from the fixture
    # CIK->ticker map is still a live call; mock it.
    monkeypatch.setattr(
        "finforge_providers.edgar_events.client.http_get_json",
        lambda url, **kw: {"0": {"cik_str": 67983, "ticker": "MNKD", "title": "MannKind"}},
    )
    cats = EdgarEventsProvider().discover("merger")
    # One hit resolves (CIK 67983 -> MNKD); the unresolved private-fund CIK is skipped.
    assert len(cats) == 1
    assert cats[0].ticker == "MNKD"
    assert cats[0].catalyst_type is CatalystType.MERGER_CLOSE
    assert cats[0].source == "edgar_events:fts"


def test_discover_unknown_endpoint_raises() -> None:
    with pytest.raises(KeyError, match="Unknown endpoint"):
        EdgarEventsProvider().discover("not_a_thing")
