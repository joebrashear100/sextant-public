"""Autopilot: MC gate computed from the deployable set; kill switch never auto-flipped."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import finforge_orchestration.autopilot as ap
from finforge_core.enums import CatalystType
from finforge_core.models.facts import (
    Catalyst,
    FundamentalMetric,
    InsiderTransaction,
    Quote,
    utcnow,
)
from finforge_orchestration.autopilot import run_autopilot
from finforge_orchestration.discovery import BinaryCatalyst
from finforge_orchestration.discovery_v2 import AsymmetricCandidate, DiscoveryV2Report
from finforge_scorer.asymmetric import AsymmetricInputs, AsymmetricScorecard
from finforge_store.db import EvidenceStore
from finforge_store.queries.facts import find_facts_by_ticker
from finforge_store.queries.orders import get_mc_gate_passed
from finforge_store.writers.facts import write_fact
from finforge_store.writers.orders import set_autotrade_state

TODAY = datetime(2026, 6, 30, 12, tzinfo=UTC)


def _store(tmp_path):  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def _seed_binary_catalyst(store: EvidenceStore, ticker: str) -> None:
    write_fact(
        store,
        Catalyst(
            ticker=ticker,
            source="seed:test",
            fetched_at=utcnow(),
            observed_at=TODAY,
            catalyst_type=CatalystType.PDUFA,
            expected_date=date(2026, 9, 1),
            binary=True,
            notes="test catalyst",
        ),
    )


class _FakeQuoteProvider:
    """Stand-in for AlpacaQuotesProvider that records the tickers it was asked for."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def fetch(self, ticker: str) -> list[Quote]:
        self.calls.append(ticker)
        return [
            Quote(
                ticker=ticker,
                source="alpaca_quotes:iex",
                fetched_at=utcnow(),
                observed_at=TODAY,
                price=Decimal("5.00"),
                volume=1_000_000,
            )
        ]


class _FakeFundamentalsProvider:
    def fetch(self, ticker: str) -> list[FundamentalMetric]:
        return [
            FundamentalMetric(
                ticker=ticker,
                source="fundamentals:cash",
                fetched_at=utcnow(),
                observed_at=TODAY,
                metric_name="cash",
                metric_value=Decimal("250000000"),
                period="TTM",
            ),
            FundamentalMetric(
                ticker=ticker,
                source="fundamentals:shares_outstanding",
                fetched_at=utcnow(),
                observed_at=TODAY,
                metric_name="shares_outstanding",
                metric_value=Decimal("280000000"),
                period="TTM",
            ),
        ]


class _FakeInsiderProvider:
    """Stand-in for InsiderTransactionsProvider — one open-market buy per ticker."""

    def fetch(self, ticker: str) -> list[InsiderTransaction]:
        return [
            InsiderTransaction(
                ticker=ticker,
                source="insider_transactions:sec_form4",
                fetched_at=utcnow(),
                observed_at=TODAY,
                insider_name="Test Insider",
                insider_title="President and CEO",
                transaction_type="buy",
                shares=4770,
                price_per_share=Decimal("52.38"),
                transaction_date=date(2026, 6, 23),
            )
        ]


def test_ingest_evidence_writes_quote_fundamentals_and_insider(tmp_path, monkeypatch) -> None:
    store = _store(tmp_path)
    _seed_binary_catalyst(store, "MNKD")
    monkeypatch.setattr(ap, "AlpacaQuotesProvider", _FakeQuoteProvider)
    monkeypatch.setattr(ap, "FundamentalsProvider", _FakeFundamentalsProvider)
    monkeypatch.setattr(ap, "InsiderTransactionsProvider", _FakeInsiderProvider)

    written = ap._ingest_evidence(store, today=TODAY, days_ahead=180)

    # 1 quote + 2 fundamentals metrics + 1 insider transaction for the one ticker.
    assert written == 4
    facts = find_facts_by_ticker(store, "MNKD", limit=50)
    kinds = {str(f.kind) for f in facts}
    assert "quote" in kinds
    assert "fundamental_metric" in kinds
    assert "insider_transaction" in kinds
    store.close()


def test_ingest_evidence_is_failsoft(tmp_path, monkeypatch) -> None:
    store = _store(tmp_path)
    _seed_binary_catalyst(store, "MNKD")

    class _Boom:
        def fetch(self, ticker: str) -> list[Quote]:
            raise RuntimeError("provider down")

    monkeypatch.setattr(ap, "AlpacaQuotesProvider", _Boom)
    monkeypatch.setattr(ap, "FundamentalsProvider", _FakeFundamentalsProvider)
    monkeypatch.setattr(ap, "InsiderTransactionsProvider", _FakeInsiderProvider)

    # A raising provider is caught per-ticker; the cycle does not abort.
    written = ap._ingest_evidence(store, today=TODAY, days_ahead=180)
    assert written == 0
    store.close()


def test_ingest_evidence_caps_universe(tmp_path, monkeypatch) -> None:
    store = _store(tmp_path)
    for t in ("AAA", "BBB", "CCC"):
        _seed_binary_catalyst(store, t)
    fake_quotes = _FakeQuoteProvider()
    monkeypatch.setattr(ap, "AlpacaQuotesProvider", lambda: fake_quotes)
    monkeypatch.setattr(ap, "FundamentalsProvider", _FakeFundamentalsProvider)
    monkeypatch.setattr(ap, "InsiderTransactionsProvider", _FakeInsiderProvider)

    ap._ingest_evidence(store, today=TODAY, days_ahead=180, cap=2)

    # Only the first two tickers (sorted) are fetched under the cap.
    assert fake_quotes.calls == ["AAA", "BBB"]
    store.close()


def _deployable_candidate(ticker: str = "DEAL") -> AsymmetricCandidate:
    card = AsymmetricScorecard(
        ticker=ticker,
        total_points=9,
        criteria=[],
        operational_filters=[],
        disqualifiers=[],
        filters_passed=True,
        disqualified=False,
        deployable=True,
        deploy_band="full",
        size_low_usd=1000,
        size_high_usd=2000,
        summary="test deployable",
    )
    cat = BinaryCatalyst(
        ticker=ticker,
        catalyst_type="merger_close",
        event_date=date(2026, 9, 1),
        days_out=63,
    )
    return AsymmetricCandidate(ticker=ticker, catalyst=cat, scorecard=card)


def test_kill_switch_off_is_honest_noop(tmp_path) -> None:
    store = _store(tmp_path)
    # Empty store, no refresh: nothing deployable, kill switch OFF (default).
    report = run_autopilot(store, today=TODAY, dry_run=True, refresh=False)
    assert report.kill_switch_enabled is False
    assert report.autotrade.reason == "disabled"
    assert report.autotrade.placed == []
    # No deployable specs -> the gate cannot pass.
    assert report.mc_gate_passed is False
    store.close()


def test_mc_gate_computed_and_set_from_deployable(tmp_path, monkeypatch) -> None:
    store = _store(tmp_path)
    set_autotrade_state(store, enabled=True)  # human arms the kill switch once

    def fake_discover(*_args, **_kwargs):  # type: ignore[no-untyped-def]
        return DiscoveryV2Report(
            generated_at=TODAY,
            days_ahead=180,
            universe_size=1,
            candidates=[_deployable_candidate()],
        )

    def fake_inputs(*_args, **_kwargs):  # type: ignore[no-untyped-def]
        # Strong positive-EV geometry so the go-live gate passes even stressed.
        return AsymmetricInputs(
            ticker="DEAL",
            p_favorable=0.93,
            upside_to_target_pct=0.6,
            downside_to_floor_pct=0.1,
        )

    monkeypatch.setattr(ap, "discover_binary_trades_v2", fake_discover)
    monkeypatch.setattr(ap, "derive_inputs_for_ticker", fake_inputs)

    report = run_autopilot(store, today=TODAY, dry_run=True, refresh=False)

    # The gate was computed from the injected deployable set and persisted.
    assert report.deployable == 1
    assert report.mc_gate_passed is True
    assert get_mc_gate_passed(store) is True
    assert report.ev_per_trade_pct is not None and report.ev_per_trade_pct > 0
    assert report.kill_switch_enabled is True
    # autopilot never flips the kill switch itself — it was armed by the test.
    store.close()


def test_autopilot_does_not_arm_kill_switch(tmp_path, monkeypatch) -> None:
    store = _store(tmp_path)

    def fake_discover(*_args, **_kwargs):  # type: ignore[no-untyped-def]
        return DiscoveryV2Report(
            generated_at=TODAY,
            days_ahead=180,
            universe_size=1,
            candidates=[_deployable_candidate()],
        )

    def fake_inputs(*_args, **_kwargs):  # type: ignore[no-untyped-def]
        return AsymmetricInputs(
            ticker="DEAL",
            p_favorable=0.93,
            upside_to_target_pct=0.6,
            downside_to_floor_pct=0.1,
        )

    monkeypatch.setattr(ap, "discover_binary_trades_v2", fake_discover)
    monkeypatch.setattr(ap, "derive_inputs_for_ticker", fake_inputs)

    report = run_autopilot(store, today=TODAY, dry_run=True, refresh=False)
    # Even with a passing gate and a deployable card, the switch stays OFF and
    # nothing is placed until a human arms it.
    assert report.mc_gate_passed is True
    assert report.kill_switch_enabled is False
    assert report.autotrade.reason == "disabled"
    assert report.autotrade.placed == []
    store.close()
