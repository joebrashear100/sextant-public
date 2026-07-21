"""LLM call interface — abstracted so agents can swap real Anthropic for fixtures.

In production, ``LiveLLMClient`` calls Anthropic via the ``anthropic`` SDK with
``instructor`` for typed responses. In test mode (``FINFORGE_FIXTURE_MODE=1``),
``FixtureLLMClient`` returns canned responses keyed by (agent, ticker).

This wrapper lets POC tests exercise the full pipeline without an API key.
"""

from __future__ import annotations

import json
import os
from importlib.resources import files
from pathlib import Path
from typing import Any, Protocol


class LLMClient(Protocol):
    """Minimal LLM interface used by agents."""

    name: str

    def complete_typed(
        self,
        *,
        system: str,
        user: str,
        agent_name: str,
        ticker: str,
        schema: type[Any],
    ) -> tuple[Any, dict[str, Any]]:
        """Returns (typed_response, usage_dict).

        usage_dict = {"input_tokens": int, "output_tokens": int, "cost_usd": Decimal | None,
                      "model": str, "latency_ms": int}.
        """
        ...


def llm_fixture_mode_active() -> bool:
    return os.environ.get("FINFORGE_FIXTURE_MODE", "0") == "1"


def claude_cli_mode_active() -> bool:
    """True when ``FINFORGE_JUDGE_BACKEND=claude_cli`` selects the headless CLI transport."""
    return os.environ.get("FINFORGE_JUDGE_BACKEND", "") == "claude_cli"


class FixtureLLMClient:
    """Returns canned LLM responses from fixture files.

    Fixtures live at ``finforge_agents/fixtures/llm/<agent_name>_<TICKER>.json``
    with schema ``{"output": {...}, "input_tokens": N, "output_tokens": N, "model": "..."}``.
    """

    name = "fixture"

    def complete_typed(
        self,
        *,
        system: str,
        user: str,
        agent_name: str,
        ticker: str,
        schema: type[Any],
    ) -> tuple[Any, dict[str, Any]]:
        path = self._fixture_path(agent_name, ticker)
        if not path.exists():
            raise FileNotFoundError(
                f"LLM fixture missing for agent={agent_name} ticker={ticker}: {path}"
            )
        payload = json.loads(path.read_text(encoding="utf-8"))
        response = schema.model_validate(payload["output"])
        usage = {
            "input_tokens": payload.get("input_tokens", 0),
            "output_tokens": payload.get("output_tokens", 0),
            "cost_usd": None,
            "model": payload.get("model", "fixture"),
            "latency_ms": payload.get("latency_ms", 0),
        }
        return response, usage

    @staticmethod
    def _fixture_path(agent_name: str, ticker: str) -> Path:
        base = files("finforge_agents").joinpath("fixtures").joinpath("llm")
        return Path(str(base.joinpath(f"{agent_name}_{ticker.upper()}.json")))


def get_llm_client() -> LLMClient:
    """Auto-select fixture, claude-cli, or live client based on env.

    Fixture mode always wins so CI stays hermetic and never shells out
    (ADR-0015). ``FINFORGE_JUDGE_BACKEND=claude_cli`` opts into the headless
    ``claude -p`` transport; anything else keeps the SDK path (ADR-0008).
    """
    if llm_fixture_mode_active():
        return FixtureLLMClient()
    if claude_cli_mode_active():
        return _claude_cli_client()
    return _live_client()


def _live_client() -> LLMClient:
    """Live Anthropic client. Imported lazily so test runs don't pay for it."""
    from finforge_agents._llm_live import LiveLLMClient  # noqa: PLC0415

    return LiveLLMClient()


def _claude_cli_client() -> LLMClient:
    """Claude CLI client. Imported lazily so fixture/CI runs never load it."""
    from finforge_agents._llm_cli import ClaudeCliLLMClient  # noqa: PLC0415

    return ClaudeCliLLMClient()
