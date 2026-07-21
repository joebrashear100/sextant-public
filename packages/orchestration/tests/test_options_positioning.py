"""Options-positioning-gated discovery + placement (ADR-0034)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from finforge_core.models.facts import FundamentalMetric, OptionsChain
from finforge_orchestration.autotrade_config import AutotradeConfig
from finforge_orchestration.execution import OrderIntent, OrderResult
from finforge_orchestration.hypothesis_compiler import CompiledStrategy
from finforge_orchestration.options_positioning import (
    AccountBroker,
    derive_signal_for_ticker,
    discover_options_positioning_trades,
    run_options_positioning_cycle,
)
from finforge_store.db import EvidenceStore
from finforge_store.queries.orders import count_open_binary_tickers
from finforge_store.writers.facts import write_fact
from finforge_store.writers.hypotheses import upsert_hypothesis
from finforge_store.writers.orders import set_autotrade_state, write_order
from finforge_store.writers.securities import register_security

TODAY = datetime(2026, 7, 3, 12, tzinfo=UTC)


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


def _store(tmp_path) -> EvidenceStore:  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def _seed_ticker(
    store: EvidenceStore,
    ticker: str,
    *,
    iv_percentile: float,
    volume: int,
    open_interest: int,
    observed_at: datetime = TODAY,
) -> None:
    register_security(store, ticker=ticker, active_from="2020-01-01")
    write_fact(
        store,
        FundamentalMetric(
            ticker=ticker,
            source="tradier:options_summary",
            fetched_at=observed_at,
            observed_at=observed_at,
            metric_name="iv_percentile",
            metric_value=Decimal(str(iv_percentile)),
            period="30d",
        ),
    )
    write_fact(
        store,
        OptionsChain(
            ticker=ticker,
            source="tradier:options_chain",
            fetched_at=observed_at,
            observed_at=observed_at,
            expiration=date(2026, 8, 1),
            strike=Decimal("50"),
            option_type="call",
            volume=volume,
            open_interest=open_interest,
        ),
    )


def _gated_strategy(hid: str = "op1") -> CompiledStrategy:
    return CompiledStrategy(
        hypothesis_id=hid,
        route="options_positioning",
        min_adv_usd=0.0,
        require_iv_rank_extreme=True,
        hold_days_min=1,
        hold_days_max=90,
        structure_features=("iv_rank_gated", "edge:options_positioning", "mechanical"),
    )


def _arm(store: EvidenceStore) -> None:
    set_autotrade_state(store, enabled=True, mc_gate_passed=True)


def _config(**kw: object) -> AutotradeConfig:
    return AutotradeConfig(enabled=True, **kw)  # type: ignore[arg-type]


def test_protocol_conformance() -> None:
    assert isinstance(_FakeBroker(), AccountBroker)


# -- signal derivation --------------------------------------------------------


def test_derive_signal_reads_latest_iv_and_volume_oi_ratio(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_ticker(store, "MNKD", iv_percentile=0.87, volume=600, open_interest=1000)
    signal = derive_signal_for_ticker(store, "MNKD", as_of=TODAY)
    assert signal.iv_percentile == 0.87
    assert signal.volume_oi_ratio == 0.6
    assert signal.iv_rank_extreme is True
    assert signal.unusual_volume is True
    store.close()


def test_derive_signal_excludes_facts_observed_after_cutoff(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_ticker(store, "MNKD", iv_percentile=0.87, volume=600, open_interest=1000)
    # A later, more extreme reading must not leak backward into an earlier as_of.
    _seed_ticker(
        store,
        "MNKD",
        iv_percentile=0.99,
        volume=5000,
        open_interest=1000,
        observed_at=TODAY + timedelta(days=1),
    )
    signal = derive_signal_for_ticker(store, "MNKD", as_of=TODAY)
    assert signal.iv_percentile == 0.87
    store.close()


def test_derive_signal_pools_only_the_latest_snapshot(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    register_security(store, ticker="MNKD", active_from="2020-01-01")
    stale = TODAY - timedelta(days=5)
    write_fact(
        store,
        OptionsChain(
            ticker="MNKD",
            source="tradier:options_chain",
            fetched_at=stale,
            observed_at=stale,
            expiration=date(2026, 8, 1),
            strike=Decimal("40"),
            option_type="call",
            volume=100_000,
            open_interest=100,
        ),
    )
    write_fact(
        store,
        OptionsChain(
            ticker="MNKD",
            source="tradier:options_chain",
            fetched_at=TODAY,
            observed_at=TODAY,
            expiration=date(2026, 8, 1),
            strike=Decimal("50"),
            option_type="call",
            volume=100,
            open_interest=1000,
        ),
    )
    signal = derive_signal_for_ticker(store, "MNKD", as_of=TODAY)
    # If the stale snapshot's huge volume/tiny OI leaked in, this ratio would be enormous.
    assert signal.volume_oi_ratio == 0.1
    store.close()


def test_signal_with_no_facts_is_none_not_zero(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    register_security(store, ticker="QUIET", active_from="2020-01-01")
    signal = derive_signal_for_ticker(store, "QUIET", as_of=TODAY)
    assert signal.iv_percentile is None
    assert signal.volume_oi_ratio is None
    assert signal.iv_rank_extreme is False
    assert signal.unusual_volume is False
    store.close()


# -- discovery / matching ------------------------------------------------------


def test_discover_matches_ticker_to_gated_hypothesis(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_ticker(store, "MNKD", iv_percentile=0.87, volume=100, open_interest=1000)
    candidates = discover_options_positioning_trades(store, today=TODAY, active=[_gated_strategy()])
    assert len(candidates) == 1
    assert candidates[0].ticker == "MNKD"
    assert candidates[0].hypothesis_id == "op1"
    store.close()


def test_discover_skips_ticker_failing_the_gate(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_ticker(store, "MNKD", iv_percentile=0.40, volume=100, open_interest=1000)  # not extreme
    candidates = discover_options_positioning_trades(store, today=TODAY, active=[_gated_strategy()])
    assert candidates == []
    store.close()


# -- full cycle -----------------------------------------------------------------


def test_disabled_kill_switch_is_noop(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_ticker(store, "MNKD", iv_percentile=0.87, volume=600, open_interest=1000)
    set_autotrade_state(store, mc_gate_passed=True)  # gate ok but enabled stays 0
    broker = _FakeBroker()
    report = run_options_positioning_cycle(
        store, broker, config=_config(), today=TODAY, active_hypotheses=[_gated_strategy()]
    )
    assert report.reason == "disabled"
    assert broker.submitted == []
    store.close()


def test_mc_gate_not_passed_is_noop(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_ticker(store, "MNKD", iv_percentile=0.87, volume=600, open_interest=1000)
    set_autotrade_state(store, enabled=True)  # armed but gate not passed
    broker = _FakeBroker()
    report = run_options_positioning_cycle(
        store, broker, config=_config(), today=TODAY, active_hypotheses=[_gated_strategy()]
    )
    assert report.reason == "mc_gate_not_passed"
    assert broker.submitted == []
    store.close()


def test_no_active_hypotheses_is_noop(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_ticker(store, "MNKD", iv_percentile=0.87, volume=600, open_interest=1000)
    _arm(store)
    broker = _FakeBroker()
    report = run_options_positioning_cycle(
        store, broker, config=_config(), today=TODAY, active_hypotheses=[]
    )
    assert report.reason == "no_active_hypotheses"
    assert broker.submitted == []
    store.close()


def test_places_matched_candidate_and_records_prediction(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_ticker(store, "MNKD", iv_percentile=0.87, volume=600, open_interest=1000)
    # order_outcomes.hypothesis_id is FK-constrained to hypotheses.hypothesis_id - the
    # real active list always comes from already-persisted rows (active_options_
    # positioning_hypotheses); this test's direct CompiledStrategy construction must
    # mirror that by persisting the row it references.
    upsert_hypothesis(
        store,
        hypothesis_id="op1",
        name="iv spike",
        thesis="t",
        edge_source="options_positioning",
        catalyst_gated=False,
        origin="llm",
        generation=0,
        parent_id=None,
        structure_features=["iv_rank_gated", "edge:options_positioning", "mechanical"],
        route="options_positioning",
        created_at=TODAY.isoformat(),
    )
    _arm(store)
    broker = _FakeBroker()
    report = run_options_positioning_cycle(
        store, broker, config=_config(), today=TODAY, active_hypotheses=[_gated_strategy()]
    )
    assert report.reason == "ok"
    assert len(report.placed) == 1
    assert broker.submitted[0].ticker == "MNKD"
    assert broker.submitted[0].notional_usd <= 2000  # never exceeds the shared $2k cap
    row = store.conn.execute(
        "SELECT hypothesis_id, catalyst_type, catalyst_expected_date FROM order_outcomes "
        "WHERE ticker = 'MNKD'"
    ).fetchone()
    assert row["hypothesis_id"] == "op1"
    assert row["catalyst_type"] is None
    assert row["catalyst_expected_date"] is None
    store.close()


def test_shares_global_concurrency_rail_with_catalyst_orders(tmp_path) -> None:  # type: ignore[no-untyped-def]
    """Two open orders from ANY route already consume the shared concurrency rail."""
    store = _store(tmp_path)
    _seed_ticker(store, "MNKD", iv_percentile=0.87, volume=600, open_interest=1000)
    _arm(store)
    for i, ticker in enumerate(["AAA", "BBB"]):
        write_order(
            store,
            order_id=f"c{i}",
            client_order_id=f"c-{i}",
            broker_order_id=f"b-{i}",
            ticker=ticker,
            side="buy",
            notional_usd=500,
            status="accepted",
            submitted_at=TODAY.isoformat(),
        )
    assert count_open_binary_tickers(store) == 2
    broker = _FakeBroker()
    report = run_options_positioning_cycle(
        store,
        broker,
        config=_config(max_concurrent_binaries=2),
        today=TODAY,
        active_hypotheses=[_gated_strategy()],
    )
    assert report.reason == "no_capacity"
    assert report.skipped == ["MNKD"]
    assert broker.submitted == []
    store.close()


def test_dry_run_places_nothing_real(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_ticker(store, "MNKD", iv_percentile=0.87, volume=600, open_interest=1000)
    _arm(store)
    broker = _FakeBroker(dry_run=True)
    report = run_options_positioning_cycle(
        store,
        broker,
        config=_config(dry_run=True),
        today=TODAY,
        active_hypotheses=[_gated_strategy()],
    )
    assert report.placed[0].status == "dry_run"
    row = store.conn.execute("SELECT dry_run FROM orders WHERE ticker = 'MNKD'").fetchone()
    assert row["dry_run"] == 1
    # No order_outcomes row for a dry run - nothing to grade, mirrors autotrade's own rule.
    outcome = store.conn.execute("SELECT 1 FROM order_outcomes WHERE ticker = 'MNKD'").fetchone()
    assert outcome is None
    store.close()
