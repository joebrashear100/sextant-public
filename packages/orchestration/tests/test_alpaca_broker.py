"""Tests for the paper-only Alpaca broker (mocked transport, no network)."""

from __future__ import annotations

from typing import Any

import pytest
from finforge_orchestration.brokers.alpaca import PAPER_BASE_URL, AlpacaBroker, PaperOnlyError
from finforge_orchestration.execution import BrokerAdapter, OrderIntent


def _intent(notional: int = 2000) -> OrderIntent:
    return OrderIntent(
        ticker="GILD",
        notional_usd=notional,
        client_order_id="t-1",
        rubric_points=12,
        deploy_band="full",
        rationale="test",
    )


def _broker(**kw: Any) -> AlpacaBroker:
    return AlpacaBroker(api_key="k", secret_key="s", **kw)


def test_satisfies_broker_adapter_protocol() -> None:
    assert isinstance(_broker(), BrokerAdapter)


def test_paper_only_rejects_live_url() -> None:
    with pytest.raises(PaperOnlyError):
        AlpacaBroker(base_url="https://api.alpaca.markets", api_key="k", secret_key="s")
    # The default is the paper endpoint.
    assert "paper-api" in PAPER_BASE_URL


def test_dry_run_makes_no_network_call(monkeypatch: pytest.MonkeyPatch) -> None:
    broker = _broker(dry_run=True)
    monkeypatch.setattr(broker, "_post", lambda *a, **k: pytest.fail("network call in dry-run"))
    result = broker.submit(_intent())
    assert result.status == "dry_run"
    assert result.broker_order_id == "dry-t-1"
    assert result.submitted_notional_usd == 2000


def test_submit_maps_order_and_payload(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    def fake_post(path: str, payload: dict[str, Any]) -> dict[str, Any]:
        captured["path"] = path
        captured["payload"] = payload
        return {"id": "o-123", "client_order_id": "t-1", "status": "accepted"}

    broker = _broker()
    monkeypatch.setattr(broker, "_post", fake_post)
    result = broker.submit(_intent())
    assert result.broker_order_id == "o-123"
    assert result.status == "accepted"
    assert captured["path"] == "/v2/orders"
    assert captured["payload"]["symbol"] == "GILD"
    assert captured["payload"]["notional"] == "2000"
    assert captured["payload"]["side"] == "buy"
    assert captured["payload"]["client_order_id"] == "t-1"


def test_get_account_equity(monkeypatch: pytest.MonkeyPatch) -> None:
    broker = _broker()
    monkeypatch.setattr(broker, "_get", lambda path: {"equity": "100000"})
    assert broker.get_account_equity() == 100_000.0


def test_headers_require_credentials() -> None:
    broker = AlpacaBroker(api_key="", secret_key="")
    with pytest.raises(RuntimeError, match="ALPACA_API_KEY"):
        broker._headers()
