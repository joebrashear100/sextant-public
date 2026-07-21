"""Regime tag tests."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from finforge_core.models.facts import FundamentalMetric
from finforge_regime.tag import current_regime
from finforge_store.db import EvidenceStore
from finforge_store.writers.facts import write_fact

NOW = datetime(2026, 5, 15, 12, tzinfo=UTC)


def _store(tmp_path):  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def _macro(metric_name: str, value: str) -> FundamentalMetric:
    return FundamentalMetric(
        ticker="__macro__",
        source=f"fred:{metric_name}",
        fetched_at=NOW,
        observed_at=NOW,
        metric_name=metric_name,
        metric_value=Decimal(value),
        period="latest",
    )


def test_unknown_when_no_metrics(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    r = current_regime(store, now=NOW)
    assert r.label == "unknown"
    store.close()


def test_risk_on_low_vix(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    write_fact(store, _macro("fred:VIXCLS", "12"))
    r = current_regime(store, now=NOW)
    assert r.label == "risk_on"
    assert r.vix == 12.0
    store.close()


def test_risk_off_high_vix(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    write_fact(store, _macro("fred:VIXCLS", "30"))
    r = current_regime(store, now=NOW)
    assert r.label == "risk_off"
    store.close()


def test_inverted_curve_pulls_risk_off(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    write_fact(store, _macro("fred:VIXCLS", "20"))
    write_fact(store, _macro("fred:T10Y2Y", "-0.50"))
    r = current_regime(store, now=NOW)
    assert r.yield_curve_2y10y == -0.5
    assert r.label == "risk_off"
    store.close()
