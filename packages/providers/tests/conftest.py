"""Force fixture mode for provider tests."""

from __future__ import annotations

import os

import pytest


@pytest.fixture(autouse=True)
def _fixture_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINFORGE_FIXTURE_MODE", "1")
    # Defensive: ensure no real key leaks into a test that hits the network.
    if "FINNHUB_API_KEY" in os.environ:
        monkeypatch.delenv("FINNHUB_API_KEY")
