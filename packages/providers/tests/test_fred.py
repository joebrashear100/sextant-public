"""FRED fixture-replay tests."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from finforge_core.enums import FactKind
from finforge_core.protocols import Provider
from finforge_providers.fred import FREDProvider


def test_fetch_returns_two_observations() -> None:
    p = FREDProvider()
    facts = p.fetch("MNKD")
    assert len(facts) == 2
    assert all(f.kind == FactKind.FUNDAMENTAL_METRIC for f in facts)


def test_metric_name_prefixed_fred() -> None:
    p = FREDProvider()
    facts = p.fetch("MNKD")
    assert all(f.metric_name == "fred:GDP" for f in facts)
    assert all(f.source == "fred:series" for f in facts)


def test_metric_values_parsed_as_decimal() -> None:
    p = FREDProvider()
    facts = p.fetch("MNKD")
    values = sorted(Decimal(str(f.metric_value)) for f in facts)
    assert values == [Decimal("29420.123"), Decimal("29612.541")]


def test_provider_protocol_compliance() -> None:
    p: Provider = FREDProvider()
    assert p.name == "fred"


def test_observed_at_is_publication_date_not_reference_period() -> None:
    """ADR-0031: observed_at must be realtime_start (when it was published), not
    date (the reference period it describes) - GDP for Q4 2025 wasn't known on
    2025-12-31, it was published a month later."""
    p = FREDProvider()
    facts = p.fetch("MNKD")
    by_period = {f.period: f for f in facts}

    q4_2025 = by_period["2025-Q4"]
    assert q4_2025.observed_at == datetime(2026, 1, 30, tzinfo=UTC)
    assert q4_2025.observed_at != datetime(2025, 12, 31, tzinfo=UTC)  # NOT the period-end date


def test_observation_without_realtime_start_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINFORGE_FIXTURE_MODE", "0")
    monkeypatch.setenv("FRED_API_KEY", "test-key")

    def fake_get(url: str, *, params=None, headers=None, timeout: float = 10.0):  # type: ignore[no-untyped-def]
        return {"observations": [{"date": "2026-01-01", "value": "1.0"}]}  # no realtime_start

    monkeypatch.setattr("finforge_providers.fred.client.http_get_json", fake_get)
    with pytest.raises(ValueError, match="realtime_start"):
        FREDProvider().fetch("DGS10")


def test_unknown_series_raises() -> None:
    p = FREDProvider()
    with pytest.raises(FileNotFoundError):
        p.fetch("UNKNOWN_SERIES")


def test_live_fetch_normalizes_observations(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINFORGE_FIXTURE_MODE", "0")
    monkeypatch.setenv("FRED_API_KEY", "test-key")
    captured: dict[str, object] = {}

    def fake_get(url: str, *, params=None, headers=None, timeout: float = 10.0):  # type: ignore[no-untyped-def]
        captured["url"] = url
        captured["params"] = params
        return {
            "observations": [
                {"date": "2026-06-01", "realtime_start": "2026-06-02", "value": "4.25"},
                {"date": "2026-05-01", "realtime_start": "2026-05-02", "value": "."},  # filtered
            ]
        }

    monkeypatch.setattr("finforge_providers.fred.client.http_get_json", fake_get)
    facts = FREDProvider().fetch("DGS10")
    assert len(facts) == 1  # the "." observation is dropped
    assert facts[0].metric_name == "fred:DGS10"
    assert Decimal(str(facts[0].metric_value)) == Decimal("4.25")
    assert captured["url"].endswith("/observations")  # type: ignore[union-attr]
    assert captured["params"]["series_id"] == "DGS10"  # type: ignore[index]


def test_live_requires_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINFORGE_FIXTURE_MODE", "0")
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="FRED_API_KEY"):
        FREDProvider().fetch("DGS10")
