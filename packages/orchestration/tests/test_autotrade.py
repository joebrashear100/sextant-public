"""Tests for the automatic paper-trading loop — every safety rail (FF-0148)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

from finforge_core.enums import CatalystType
from finforge_core.models.facts import Catalyst, Quote
from finforge_orchestration.autotrade import AccountBroker, run_autotrade_cycle
from finforge_orchestration.autotrade_config import AutotradeConfig
from finforge_orchestration.execution import OrderIntent, OrderResult
from finforge_store.db import EvidenceStore
from finforge_store.queries.orders import count_open_binary_tickers
from finforge_store.writers.facts import write_fact
from finforge_store.writers.orders import set_autotrade_state

TODAY = datetime(2026, 6, 30, 12, tzinfo=UTC)

_DEPLOY = {
    "p_favorable": 0.92,
    "structural_floor_pct": 0.45,
    "mispricing_source": "unrelated",
    "catalyst_days_out": 120,
    "avg_dollar_volume": 50_000_000.0,
    "has_independent_precedent": True,
    "has_primary_evidence": True,
    "has_secondary_evidence": True,
    "has_institutional_tailwind": True,
    "has_alignment_signal": True,
    "kelly_fraction": 0.6,
}


class _FakeBroker:
    def __init__(self, *, dry_run: bool = False, equity: float = 100_000.0) -> None:
        self._dry_run = dry_run
        self._equity = equity
        self.submitted: list[OrderIntent] = []

    @property
    def dry_run(self) -> bool:
        return self._dry_run

    def get_account_equity(self) -> float:
        return self._equity

    def submit(self, intent: OrderIntent) -> OrderResult:
        self.submitted.append(intent)
        status = "dry_run" if self._dry_run else "accepted"
        prefix = "dry-" if self._dry_run else "o-"
        return OrderResult(
            client_order_id=intent.client_order_id,
            broker_order_id=f"{prefix}{intent.ticker}",
            ticker=intent.ticker,
            submitted_notional_usd=intent.notional_usd,
            status=status,
        )


def _store(tmp_path, name: str = "evidence.db") -> EvidenceStore:  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / name)


def _seed_candidate(store: EvidenceStore, ticker: str) -> None:
    write_fact(
        store,
        Catalyst(
            ticker=ticker,
            source="ctgov:studies",
            fetched_at=TODAY,
            observed_at=TODAY,
            catalyst_type=CatalystType.TRIAL_READOUT,
            expected_date=date(2026, 9, 1),
            binary=True,
        ),
    )
    write_fact(
        store,
        Quote(
            ticker=ticker,
            source="alpaca:snapshot",
            fetched_at=TODAY,
            observed_at=TODAY,
            price=Decimal("50"),
            volume=1_000_000,
        ),
    )


def _arm(store: EvidenceStore) -> None:
    set_autotrade_state(store, enabled=True, mc_gate_passed=True)


def _config(**kw: object) -> AutotradeConfig:
    return AutotradeConfig(enabled=True, **kw)  # type: ignore[arg-type]


def test_protocol_conformance() -> None:
    assert isinstance(_FakeBroker(), AccountBroker)


def test_disabled_kill_switch_is_noop(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_candidate(store, "AAA")
    set_autotrade_state(store, mc_gate_passed=True)  # gate ok but enabled stays 0
    broker = _FakeBroker()
    report = run_autotrade_cycle(
        store, broker, config=_config(), today=TODAY, overlay={"AAA": _DEPLOY}
    )
    assert report.reason == "disabled"
    assert report.placed == []
    assert broker.submitted == []
    store.close()


def test_mc_gate_not_passed_is_noop(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_candidate(store, "AAA")
    set_autotrade_state(store, enabled=True)  # armed but gate not passed
    broker = _FakeBroker()
    report = run_autotrade_cycle(
        store, broker, config=_config(), today=TODAY, overlay={"AAA": _DEPLOY}
    )
    assert report.reason == "mc_gate_not_passed"
    assert broker.submitted == []
    store.close()


def test_dry_run_audits_but_places_nothing_real(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_candidate(store, "AAA")
    _arm(store)
    report = run_autotrade_cycle(
        store,
        _FakeBroker(dry_run=True),
        config=_config(dry_run=True),
        today=TODAY,
        overlay={"AAA": _DEPLOY},
    )
    assert len(report.placed) == 1
    assert report.placed[0].status == "dry_run"
    row = store.conn.execute("SELECT status, dry_run FROM orders").fetchone()
    assert row["status"] == "dry_run" and row["dry_run"] == 1
    # dry-run orders do not count as open positions.
    assert count_open_binary_tickers(store) == 0
    store.close()


def test_live_fake_places_one_and_caps_at_2k(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_candidate(store, "AAA")
    _arm(store)
    broker = _FakeBroker()
    report = run_autotrade_cycle(
        store, broker, config=_config(), today=TODAY, overlay={"AAA": _DEPLOY}
    )
    assert len(report.placed) == 1
    assert report.placed[0].status == "accepted"
    assert broker.submitted[0].notional_usd == 2000  # $2k cap
    assert count_open_binary_tickers(store) == 1
    store.close()


def test_concurrency_rail_blocks_third(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    overlay = {}
    for t in ("AAA", "BBB", "CCC"):
        _seed_candidate(store, t)
        overlay[t] = _DEPLOY
    _arm(store)
    report = run_autotrade_cycle(
        store,
        _FakeBroker(),
        config=_config(max_concurrent_binaries=2),
        today=TODAY,
        overlay=overlay,
    )
    assert len(report.placed) == 2  # only 2 of 3 deployable placed
    assert len(report.skipped) == 1
    assert count_open_binary_tickers(store) == 2
    store.close()


def test_autotrade_with_llm_judge_places(tmp_path) -> None:  # type: ignore[no-untyped-def]
    # Autonomous judgment: the fixture LLM judge supplies MNKD's qualitative
    # overlay (P, floor, evidence) -> deployable -> placed. No human overlay.
    store = _store(tmp_path)
    _seed_candidate(store, "MNKD")
    _arm(store)
    broker = _FakeBroker()
    report = run_autotrade_cycle(store, broker, config=_config(), today=TODAY, judge=True)
    assert len(report.placed) == 1
    assert report.placed[0].ticker == "MNKD"
    # the judgment was persisted for provenance
    n = store.conn.execute(
        "SELECT COUNT(*) AS c FROM agent_runs WHERE agent_name = 'judge'"
    ).fetchone()["c"]
    assert n == 1
    store.close()


def test_non_deployable_never_sized(tmp_path) -> None:  # type: ignore[no-untyped-def]
    # Mechanical-only candidate (no overlay) -> not deployable -> never placed.
    store = _store(tmp_path)
    _seed_candidate(store, "AAA")
    _arm(store)
    broker = _FakeBroker()
    report = run_autotrade_cycle(store, broker, config=_config(), today=TODAY)
    assert report.candidates_seen == 0
    assert report.placed == []
    assert broker.submitted == []
    n = store.conn.execute("SELECT COUNT(*) AS c FROM orders").fetchone()["c"]
    assert n == 0
    store.close()
