"""Copilot Money fixture-replay tests."""

from __future__ import annotations

from decimal import Decimal

import pytest
from finforge_core.enums import FactKind
from finforge_core.protocols import Provider
from finforge_providers.copilot import CopilotProvider


def test_fetch_returns_three_observations() -> None:
    p = CopilotProvider()
    facts = p.fetch("MNKD")
    assert len(facts) == 3
    assert all(f.kind == FactKind.FUNDAMENTAL_METRIC for f in facts)


def test_metric_name_is_net_worth() -> None:
    p = CopilotProvider()
    facts = p.fetch("MNKD")
    assert all(f.metric_name == "net_worth" for f in facts)
    assert all(f.source == "copilot:net_worth" for f in facts)


def test_values_monotonically_increasing() -> None:
    p = CopilotProvider()
    facts = p.fetch("MNKD")
    values = [Decimal(str(f.metric_value)) for f in facts]
    assert values == sorted(values)


def test_provider_protocol_compliance() -> None:
    p: Provider = CopilotProvider()
    assert p.name == "copilot"


def test_unknown_household_raises() -> None:
    p = CopilotProvider()
    with pytest.raises(FileNotFoundError):
        p.fetch("UNKNOWN_HOUSEHOLD")
