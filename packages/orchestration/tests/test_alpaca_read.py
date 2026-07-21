"""Read-only Alpaca reconciliation client (mocked transport, no network)."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from finforge_orchestration.brokers.alpaca import PaperOnlyError
from finforge_orchestration.brokers.alpaca_read import AlpacaReadClient


def _client() -> AlpacaReadClient:
    return AlpacaReadClient(api_key="k", secret_key="s")


def test_paper_only_rejects_live_url() -> None:
    with pytest.raises(PaperOnlyError):
        AlpacaReadClient(base_url="https://api.alpaca.markets", api_key="k", secret_key="s")


def test_list_positions_parses_list(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client()
    monkeypatch.setattr(
        client, "_get", lambda url, params=None: [{"symbol": "MNKD", "qty": "279.6"}]
    )
    positions = client.list_positions()
    assert positions == [{"symbol": "MNKD", "qty": "279.6"}]


def test_get_order_by_client_id_found(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    def fake_get(url: str, *, params: dict[str, str] | None = None) -> Any:
        captured["url"] = url
        captured["params"] = params
        return {"id": "o-1", "status": "filled", "filled_avg_price": "4.29"}

    client = _client()
    monkeypatch.setattr(client, "_get", fake_get)
    order = client.get_order_by_client_id("c-1")
    assert order is not None and order["status"] == "filled"
    assert "orders:by_client_order_id" in captured["url"]
    assert captured["params"] == {"client_order_id": "c-1"}


def test_get_order_by_client_id_404_returns_none(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_get(url: str, *, params: dict[str, str] | None = None) -> Any:
        request = httpx.Request("GET", url)
        raise httpx.HTTPStatusError(
            "not found", request=request, response=httpx.Response(404, request=request)
        )

    client = _client()
    monkeypatch.setattr(client, "_get", fake_get)
    assert client.get_order_by_client_id("missing") is None


def test_latest_price_parses_trade(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client()
    monkeypatch.setattr(client, "_get", lambda url, params=None: {"trade": {"p": 4.215}})
    assert client.latest_price("MNKD") == 4.215


def test_latest_price_swallows_http_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_get(url: str, *, params: dict[str, str] | None = None) -> Any:
        raise httpx.ConnectError("boom")

    client = _client()
    monkeypatch.setattr(client, "_get", fake_get)
    assert client.latest_price("MNKD") is None


def test_headers_require_credentials() -> None:
    client = AlpacaReadClient(api_key="", secret_key="")
    with pytest.raises(RuntimeError, match="ALPACA_API_KEY"):
        client._headers()
