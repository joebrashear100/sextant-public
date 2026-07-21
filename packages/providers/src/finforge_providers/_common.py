"""Shared provider helpers — no cross-provider state, just utilities."""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from typing import Any, TypeVar

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

T = TypeVar("T")

_DEFAULT_TIMEOUT_SEC = 10.0


def fixture_mode_active() -> bool:
    """When set, providers should hit local fixtures instead of the network.

    Set automatically in CI and in tests. Production runs leave it unset.
    """
    return os.environ.get("FINFORGE_FIXTURE_MODE", "0") == "1"


def with_retries(fn: Callable[..., T]) -> Callable[..., T]:
    """Standard retry policy: 3 attempts, exponential backoff 0.5s -> 4s."""
    decorated: Callable[..., T] = retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=0.5, min=0.5, max=4.0),
        retry=retry_if_exception_type((ConnectionError, TimeoutError)),
        reraise=True,
    )(fn)
    return decorated


@with_retries
def http_get_json(
    url: str,
    *,
    params: Mapping[str, str | int] | None = None,
    headers: Mapping[str, str] | None = None,
    timeout: float = _DEFAULT_TIMEOUT_SEC,
) -> Any:
    """Shared GET -> parsed JSON for provider live calls.

    Mirrors the finnhub adapter's ``_http_get`` (httpx + raise_for_status) so the
    live providers don't each reimplement it. The outbound proxy + CA bundle are
    read from the environment by httpx; TLS verification is never disabled.
    Tests monkeypatch this function to cover live branches without real network.
    """
    with httpx.Client(timeout=timeout) as client:
        response = client.get(url, params=params, headers=headers)
        response.raise_for_status()
        return response.json()


@with_retries
def http_get_text(
    url: str,
    *,
    params: Mapping[str, str | int] | None = None,
    headers: Mapping[str, str] | None = None,
    timeout: float = _DEFAULT_TIMEOUT_SEC,
) -> str:
    """Shared GET -> response text, for the best-effort HTML/RSS scrapers (T5).

    Same transport contract as ``http_get_json`` (proxy/CA from env, TLS never
    disabled, monkeypatched in tests). Callers must parse defensively — scraped
    markup is fragile by nature.
    """
    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        response = client.get(url, params=params, headers=headers)
        response.raise_for_status()
        return response.text
