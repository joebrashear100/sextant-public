"""Mocked tests for the live Anthropic LLM client (no network) — FF-0014."""

from __future__ import annotations

from typing import Any

import pytest
from finforge_agents._llm_live import LiveLLMClient
from pydantic import BaseModel


class _Out(BaseModel):
    verdict: str
    score: float


class _FakeUsage:
    input_tokens = 11
    output_tokens = 22


class _FakeCompletion:
    usage = _FakeUsage()


class _FakeMessages:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def create_with_completion(self, **kwargs: Any) -> tuple[Any, _FakeCompletion]:
        self.calls.append(kwargs)
        model = kwargs["response_model"]
        return model(verdict="bull", score=0.8), _FakeCompletion()


class _FakeClient:
    def __init__(self) -> None:
        self.messages = _FakeMessages()


def test_complete_typed_returns_schema_and_usage(monkeypatch: pytest.MonkeyPatch) -> None:
    client = LiveLLMClient(api_key="k", model="test-model")
    fake = _FakeClient()
    monkeypatch.setattr(client, "_ensure_client", lambda: fake)
    resp, usage = client.complete_typed(
        system="s", user="u", agent_name="judge", ticker="GILD", schema=_Out
    )
    assert isinstance(resp, _Out)
    assert resp.verdict == "bull"
    assert usage["input_tokens"] == 11
    assert usage["output_tokens"] == 22
    assert usage["model"] == "test-model"
    assert usage["cost_usd"] is None
    # The schema is forwarded to the SDK as the response_model.
    assert fake.messages.calls[0]["response_model"] is _Out


def test_missing_api_key_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    client = LiveLLMClient(api_key="")
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        client.complete_typed(system="s", user="u", agent_name="a", ticker="X", schema=_Out)


def test_model_defaults_to_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINFORGE_LLM_MODEL", "env-model")
    assert LiveLLMClient(api_key="k")._model == "env-model"
