"""Live LLM client — Anthropic via ``instructor`` for typed responses (FF-0014).

Imported only when not in fixture mode. The ``anthropic`` and ``instructor``
packages are imported lazily inside ``_ensure_client`` so that:

- fixture/CI runs never need them installed, and
- this module type-checks via the mypy ``ignore_missing_imports`` override even
  when they are absent.

A live run requires those two packages installed and ``ANTHROPIC_API_KEY`` set.
The model is read from ``FINFORGE_LLM_MODEL`` (so it is configurable per
environment rather than hard-coded).
"""

from __future__ import annotations

import os
import time
from typing import Any

_DEFAULT_MODEL = "claude-sonnet-4-6"
_MAX_TOKENS = 4096


class LiveLLMClient:
    """Calls Anthropic with a Pydantic ``response_model`` and reports token usage."""

    name = "anthropic"

    def __init__(self, *, api_key: str | None = None, model: str | None = None) -> None:
        self._api_key = api_key if api_key is not None else os.environ.get("ANTHROPIC_API_KEY", "")
        self._model = model or os.environ.get("FINFORGE_LLM_MODEL", _DEFAULT_MODEL)
        self._client: Any | None = None

    def _ensure_client(self) -> Any:
        if self._client is None:
            if not self._api_key:
                raise RuntimeError("ANTHROPIC_API_KEY not set; cannot make live LLM call")
            import instructor  # noqa: PLC0415
            from anthropic import Anthropic  # noqa: PLC0415

            self._client = instructor.from_anthropic(Anthropic(api_key=self._api_key))
        return self._client

    def complete_typed(
        self,
        *,
        system: str,
        user: str,
        agent_name: str,
        ticker: str,
        schema: type[Any],
    ) -> tuple[Any, dict[str, Any]]:
        client = self._ensure_client()
        start = time.monotonic()
        response, completion = client.messages.create_with_completion(
            model=self._model,
            max_tokens=_MAX_TOKENS,
            system=system,
            messages=[{"role": "user", "content": user}],
            response_model=schema,
        )
        latency_ms = int((time.monotonic() - start) * 1000)
        usage = completion.usage
        usage_dict: dict[str, Any] = {
            "input_tokens": int(getattr(usage, "input_tokens", 0)),
            "output_tokens": int(getattr(usage, "output_tokens", 0)),
            "cost_usd": None,
            "model": self._model,
            "latency_ms": latency_ms,
        }
        return response, usage_dict
