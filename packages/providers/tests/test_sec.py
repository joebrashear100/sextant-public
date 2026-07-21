"""SEC fixture-replay + live-branch tests."""

from __future__ import annotations

import pytest
from finforge_core.protocols import Provider
from finforge_providers.sec import SECProvider


def test_fetch_returns_filings() -> None:
    p = SECProvider()
    facts = p.fetch("MNKD")
    assert len(facts) == 3
    assert all(f.form_type == "8-K" for f in facts)
    assert all(f.source == "sec:edgar" for f in facts)


def test_filings_have_item_codes() -> None:
    p = SECProvider()
    facts = p.fetch("MNKD")
    earnings_8k = next(f for f in facts if "Item 2.02" in f.item_codes)
    assert "Item 9.01" in earnings_8k.item_codes


def test_provider_protocol_compliance() -> None:
    p: Provider = SECProvider()
    assert p.name == "sec"


def _fake_edgar(submissions: dict[str, object]):  # type: ignore[no-untyped-def]
    def fake_get(url: str, *, params=None, headers=None, timeout: float = 10.0):  # type: ignore[no-untyped-def]
        if "company_tickers" in url:
            return {"0": {"cik_str": 67983, "ticker": "MNKD", "title": "MannKind"}}
        return submissions

    return fake_get


def test_live_8k_listing_normalizes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINFORGE_FIXTURE_MODE", "0")
    submissions = {
        "filings": {
            "recent": {
                "form": ["8-K", "10-Q", "8-K"],
                "accessionNumber": ["0000067983-26-000001", "x", "0000067983-26-000003"],
                "filingDate": ["2026-06-01", "2026-05-01", "2026-04-01"],
                "primaryDocument": ["a.htm", "b.htm", "c.htm"],
                "items": ["2.02,9.01", "", "8.01"],
            }
        }
    }
    monkeypatch.setattr("finforge_providers.sec.client.http_get_json", _fake_edgar(submissions))
    facts = SECProvider().fetch("MNKD")
    assert len(facts) == 2  # only the 8-Ks
    assert all(f.form_type == "8-K" for f in facts)
    earnings = next(f for f in facts if "2.02" in f.item_codes)
    assert "9.01" in earnings.item_codes
    assert earnings.url is not None and "000006798326000001" in earnings.url


def test_live_unknown_ticker_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINFORGE_FIXTURE_MODE", "0")

    def fake_get(url: str, *, params=None, headers=None, timeout: float = 10.0):  # type: ignore[no-untyped-def]
        return {"0": {"cik_str": 1, "ticker": "OTHER", "title": "Other"}}

    monkeypatch.setattr("finforge_providers.sec.client.http_get_json", fake_get)
    with pytest.raises(RuntimeError, match="no CIK"):
        SECProvider().fetch("MNKD")
