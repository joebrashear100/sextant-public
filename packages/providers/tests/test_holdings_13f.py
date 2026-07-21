"""Holdings 13F fixture-replay tests."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from finforge_core.enums import FactKind
from finforge_core.protocols import Provider
from finforge_providers.holdings_13f import Holdings13FProvider


def test_fetch_returns_three_filers() -> None:
    p = Holdings13FProvider()
    facts = p.fetch("MNKD")
    assert len(facts) == 3
    assert all(f.kind == FactKind.HOLDING_13F for f in facts)


def test_new_position_flagged() -> None:
    p = Holdings13FProvider()
    facts = p.fetch("MNKD")
    new = next(f for f in facts if f.filer_name == "Example Capital Management LP")
    assert new.is_new_position is True
    assert new.is_closed_position is False
    assert new.shares_held == 2500000
    assert new.value_usd == Decimal("12500000")
    assert new.pct_of_portfolio == 3.2


def test_closed_position_flagged_with_zero_shares() -> None:
    p = Holdings13FProvider()
    facts = p.fetch("MNKD")
    closed = next(f for f in facts if f.filer_name == "Horizon Quant Partners")
    assert closed.is_closed_position is True
    assert closed.shares_held == 0


def test_provider_protocol_compliance() -> None:
    p: Provider = Holdings13FProvider()
    assert p.name == "holdings_13f"


def test_unknown_ticker_raises() -> None:
    p = Holdings13FProvider()
    with pytest.raises(FileNotFoundError):
        p.fetch("UNKNOWN_TICKER")


def test_observed_at_is_filing_date_not_period_end() -> None:
    """ADR-0031: holdings become knowable when the 13F-HR was filed, not on the
    period-end date the holdings describe (Q1 2026 holdings weren't public on
    2026-03-31 - filers have 45 days after quarter-end to file)."""
    p = Holdings13FProvider()
    facts = p.fetch("MNKD")
    assert all(f.observed_at.date() != f.period_end for f in facts)
    assert all(f.observed_at > datetime(2026, 3, 31, tzinfo=UTC) for f in facts)


def test_payload_without_filed_at_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    p = Holdings13FProvider()

    def fake_call(ticker: str) -> dict[str, Any]:
        return {
            "filers": [
                {
                    "filer_cik": "0001067983",
                    "filer_name": "Example Capital Management LP",
                    "shares_held": 100,
                    "value_usd": 500,
                    "period_end": "2026-03-31",
                }
            ]
        }

    monkeypatch.setattr(p, "_call", fake_call)
    with pytest.raises(ValueError, match="filed_at"):
        p.fetch("MNKD")


def test_live_fetch_raises_not_implemented(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINFORGE_FIXTURE_MODE", "0")
    p = Holdings13FProvider()
    with pytest.raises(NotImplementedError, match="CUSIP"):
        p.fetch("MNKD")
