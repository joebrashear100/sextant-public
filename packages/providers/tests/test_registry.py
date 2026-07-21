"""Provider registry tests."""

from __future__ import annotations

import pytest
from finforge_providers.registry import get_provider, list_providers

_EXPECTED = {
    "finnhub",
    "yfinance",
    "sec",
    "openbb",
    "fred",
    "ctgov",
    "openfda",
    "snaptrade",
    "copilot",
    "finance_toolkit",
    "tradier",
    "fundamentals",
    "biotech_events",
    "insider_transactions",
    "alpaca_quotes",
}


def test_lists_known_providers() -> None:
    assert set(list_providers()) >= _EXPECTED


def test_get_provider_returns_protocol() -> None:
    p = get_provider("finnhub")
    assert p.name == "finnhub"


def test_unknown_provider_raises() -> None:
    with pytest.raises(KeyError):
        get_provider("nonexistent")


@pytest.mark.parametrize("name", sorted(_EXPECTED))
def test_each_registered_provider_constructs(name: str) -> None:
    p = get_provider(name)
    assert p.name == name
