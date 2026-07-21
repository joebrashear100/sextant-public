"""Tests for connector-driven derivation of v2.0 qualitative criteria (FF-0142)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

from finforge_core.enums import CatalystType
from finforge_core.models.facts import Catalyst, FundamentalMetric, NewsItem, Quote, TrialUpdate
from finforge_orchestration.derivation import (
    catalyst_upside_pct,
    institutional_tailwind,
    load_base_rates,
    p_prior_from_trials,
    structural_floor_pct,
)

TODAY = datetime(2026, 6, 30, 12, tzinfo=UTC)


def _quote(price: str) -> Quote:
    return Quote(
        ticker="AAA",
        source="alpaca:snapshot",
        fetched_at=TODAY,
        observed_at=TODAY,
        price=Decimal(price),
        volume=1_000_000,
    )


def _metric(name: str, value: float) -> FundamentalMetric:
    return FundamentalMetric(
        ticker="AAA",
        source="finnhub:financials",
        fetched_at=TODAY,
        observed_at=TODAY,
        metric_name=name,
        metric_value=Decimal(str(value)),
        period="TTM",
    )


def _trial(phase: str, indication: str) -> TrialUpdate:
    return TrialUpdate(
        ticker="AAA",
        source="ctgov:studies",
        fetched_at=TODAY,
        observed_at=TODAY,
        nct_id="NCT01234567",
        indication=indication,
        phase=phase,
        status="Completed",  # type: ignore[arg-type]
    )


def test_base_rates_load() -> None:
    table = load_base_rates()
    assert table[("Phase 3", "oncology")] == 0.40
    assert table[("Phase 3", "default")] == 0.50


def test_p_prior_uses_indication_then_default() -> None:
    assert p_prior_from_trials([_trial("Phase 3", "Oncology")]) == 0.40
    assert p_prior_from_trials([_trial("Phase 3", "unknown_indication")]) == 0.50
    assert p_prior_from_trials([_trial("Phase 2", "Oncology")]) == 0.24


def test_p_prior_none_without_trials() -> None:
    assert p_prior_from_trials([_quote("10")]) is None


def test_structural_floor_from_cash_per_share() -> None:
    # $500M cash / 100M shares = $5/share; price $10 -> floor covers 50%.
    facts = [_metric("cash", 500_000_000), _metric("shares_outstanding", 100_000_000), _quote("10")]
    assert structural_floor_pct(facts) == 0.5


def test_structural_floor_none_without_inputs() -> None:
    assert structural_floor_pct([_quote("10")]) is None
    assert structural_floor_pct([_metric("cash", 1_000)]) is None


def test_institutional_tailwind_keyword_scan() -> None:
    btd = Catalyst(
        ticker="AAA",
        source="openfda:events",
        fetched_at=TODAY,
        observed_at=TODAY,
        catalyst_type=CatalystType.PDUFA,
        expected_date=date(2026, 9, 1),
        binary=True,
        notes="Granted Breakthrough Therapy designation",
    )
    assert institutional_tailwind([btd]) is True
    news = NewsItem(
        ticker="AAA",
        source="alpaca:news",
        fetched_at=TODAY,
        observed_at=TODAY,
        headline="Company gets Priority Review",
        publisher="Reuters",
    )
    assert institutional_tailwind([news]) is True
    assert institutional_tailwind([_quote("10")]) is False


def test_catalyst_upside_from_expected_magnitude() -> None:
    cat = Catalyst(
        ticker="AAA",
        source="openfda:events",
        fetched_at=TODAY,
        observed_at=TODAY,
        catalyst_type=CatalystType.PDUFA,
        expected_date=date(2026, 9, 1),
        binary=True,
        expected_magnitude_pct=0.6,
    )
    assert catalyst_upside_pct([cat]) == 0.6
    assert catalyst_upside_pct([_quote("10")]) is None
