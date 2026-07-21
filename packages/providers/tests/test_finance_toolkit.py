"""FinanceToolkit fixture-replay tests."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from finforge_core.enums import FactKind
from finforge_core.protocols import Provider
from finforge_providers.finance_toolkit import FinanceToolkitProvider


def test_fetch_returns_three_ratios() -> None:
    p = FinanceToolkitProvider()
    facts = p.fetch("MNKD")
    assert len(facts) == 3
    assert all(f.kind == FactKind.FUNDAMENTAL_METRIC for f in facts)


def test_expected_ratio_set() -> None:
    p = FinanceToolkitProvider()
    facts = p.fetch("MNKD")
    names = {f.metric_name for f in facts}
    assert names == {"current_ratio", "quick_ratio", "debt_to_equity"}


def test_formula_version_attached() -> None:
    p = FinanceToolkitProvider()
    facts = p.fetch("MNKD")
    assert all(f.formula_version == "finance-toolkit-1.x" for f in facts)


def test_current_ratio_value() -> None:
    p = FinanceToolkitProvider()
    facts = p.fetch("MNKD")
    cr = next(f for f in facts if f.metric_name == "current_ratio")
    assert cr.metric_value == Decimal("2.41")


def test_provider_protocol_compliance() -> None:
    p: Provider = FinanceToolkitProvider()
    assert p.name == "finance_toolkit"


def test_unknown_ticker_raises() -> None:
    p = FinanceToolkitProvider()
    with pytest.raises(FileNotFoundError):
        p.fetch("UNKNOWN_TICKER")


def test_observed_at_is_source_filing_date_not_period_end() -> None:
    """ADR-0031: a ratio has no publication date of its own - it becomes knowable
    when the statement it was computed from was filed, not on the period-end date
    the ratio describes (Q1 2026 ratios weren't knowable on 2026-03-31)."""
    p = FinanceToolkitProvider()
    facts = p.fetch("MNKD")
    assert all(f.observed_at == datetime(2026, 5, 8, tzinfo=UTC) for f in facts)
    assert all(f.observed_at != datetime(2026, 3, 31, tzinfo=UTC) for f in facts)


def test_payload_without_source_filed_at_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    p = FinanceToolkitProvider()

    def fake_call(endpoint: str, ticker: str) -> dict[str, Any]:
        return {"ticker": ticker, "period": "Q1 2026", "ratios": {"current_ratio": 2.41}}

    monkeypatch.setattr(p, "_call", fake_call)
    with pytest.raises(ValueError, match="source_filed_at"):
        p.fetch("MNKD")
