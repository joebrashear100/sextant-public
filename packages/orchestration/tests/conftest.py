"""Force fixture mode for orchestration tests."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _fixture_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINFORGE_FIXTURE_MODE", "1")
