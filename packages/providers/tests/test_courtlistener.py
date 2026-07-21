"""courtlistener connector: fixture mapping + party resolver + mocked live (T4)."""

from __future__ import annotations

import pytest
from finforge_core.enums import CatalystType
from finforge_core.protocols import Provider
from finforge_providers.courtlistener import CourtListenerProvider


def test_protocol_compliance() -> None:
    p: Provider = CourtListenerProvider()
    assert p.name == "courtlistener"


def test_fetch_maps_and_classifies() -> None:
    facts = CourtListenerProvider().fetch("MNKD")
    assert len(facts) == 2
    assert all(f.binary and f.source == "courtlistener:search" for f in facts)
    # "FTC v. MannKind" -> antitrust; the patent case -> generic court ruling.
    assert any(f.catalyst_type is CatalystType.ANTITRUST_DECISION for f in facts)
    assert any(f.catalyst_type is CatalystType.COURT_RULING for f in facts)
    assert all(f.notes is not None and f.notes.startswith("~") for f in facts)


def test_unmapped_ticker_returns_empty() -> None:
    # No curated party mapping -> nothing, never a guess.
    assert CourtListenerProvider().fetch("ZZZZ") == []


def test_live_search_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINFORGE_FIXTURE_MODE", "0")
    monkeypatch.setenv("COURTLISTENER_TOKEN", "secret")

    captured: dict[str, object] = {}

    def fake_get(url: str, *, params=None, headers=None, timeout: float = 10.0):  # type: ignore[no-untyped-def]
        captured["params"] = params
        captured["headers"] = headers
        return {
            "results": [
                {
                    "caseName": "DOJ Antitrust Div v. Google",
                    "court": "N.D. Cal.",
                    "dateFiled": "2026-01-05",
                }
            ]
        }

    monkeypatch.setattr("finforge_providers.courtlistener.client.http_get_json", fake_get)
    facts = CourtListenerProvider().fetch("GOOGL")
    assert len(facts) == 1
    assert facts[0].catalyst_type is CatalystType.ANTITRUST_DECISION
    # auth token threaded; party query built from the curated map.
    assert captured["headers"]["Authorization"] == "Token secret"  # type: ignore[index]
    assert "google" in captured["params"]["q"]  # type: ignore[index]
