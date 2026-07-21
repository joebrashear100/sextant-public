"""Phase 1: hypothesis attribution in the autotrade cycle (the closed meta loop)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

from finforge_core.enums import CatalystType, EdgeSource
from finforge_core.models.facts import Catalyst, Quote
from finforge_core.models.hypothesis import Hypothesis
from finforge_orchestration.autotrade import (
    _gates_satisfied,
    _match_hypothesis,
    run_autotrade_cycle,
)
from finforge_orchestration.autotrade_config import AutotradeConfig
from finforge_orchestration.execution import OrderIntent, OrderResult
from finforge_orchestration.hypothesis_compiler import compile_hypothesis
from finforge_scorer.asymmetric import AsymmetricInputs
from finforge_store.db import EvidenceStore
from finforge_store.writers.facts import write_fact
from finforge_store.writers.hypotheses import upsert_hypothesis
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

    @property
    def dry_run(self) -> bool:
        return self._dry_run

    def get_account_equity(self) -> float:
        return self._equity

    def submit(self, intent: OrderIntent) -> OrderResult:
        return OrderResult(
            client_order_id=intent.client_order_id,
            broker_order_id=f"o-{intent.ticker}",
            ticker=intent.ticker,
            submitted_notional_usd=intent.notional_usd,
            status="accepted",
        )


def _store(tmp_path) -> EvidenceStore:  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def _seed(store: EvidenceStore, ticker: str, ctype: CatalystType) -> None:
    write_fact(
        store,
        Catalyst(
            ticker=ticker,
            source="ctgov:studies",
            fetched_at=TODAY,
            observed_at=TODAY,
            catalyst_type=ctype,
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


def _compiled(
    ctype: CatalystType, *, floor: bool = False, edge: EdgeSource = EdgeSource.CATALYST_BASE_RATE
):
    return compile_hypothesis(
        Hypothesis(
            name=f"{ctype.value}{'+floor' if floor else ''}",
            thesis="t",
            edge_source=edge,
            catalyst_gated=True,
            catalyst_types=(ctype,),
            require_structural_floor=floor,
        )
    )


def _inputs(**over: object) -> AsymmetricInputs:
    base: dict[str, object] = {"ticker": "AAA", "p_favorable": 0.9}
    base.update(over)
    return AsymmetricInputs(**base)  # type: ignore[arg-type]


# -- unit: matching + gates ---------------------------------------------------


def test_gates_satisfied_floor_insider_evidence() -> None:
    floor_hyp = _compiled(CatalystType.TRIAL_READOUT, floor=True)
    assert _gates_satisfied(_inputs(structural_floor_pct=0.4), floor_hyp)
    assert not _gates_satisfied(_inputs(structural_floor_pct=None), floor_hyp)


def test_match_picks_most_specific() -> None:
    bare = _compiled(CatalystType.TRIAL_READOUT)
    floored = _compiled(CatalystType.TRIAL_READOUT, floor=True)
    # candidate HAS a floor -> both match, the floor-gated (more features) wins.
    hid = _match_hypothesis(_inputs(structural_floor_pct=0.4), "trial_readout", [bare, floored])
    assert hid == floored.hypothesis_id


def test_match_none_when_type_out_of_scope() -> None:
    pdufa = _compiled(CatalystType.PDUFA)
    assert _match_hypothesis(_inputs(), "trial_readout", [pdufa]) is None


def test_match_none_when_gate_unmet() -> None:
    floored = _compiled(CatalystType.TRIAL_READOUT, floor=True)
    # right type, but no floor on the candidate -> not an instance of this structure.
    assert _match_hypothesis(_inputs(structural_floor_pct=None), "trial_readout", [floored]) is None


def test_match_none_when_no_active() -> None:
    assert _match_hypothesis(_inputs(), "trial_readout", None) is None


# -- integration: the stamp lands on the outcome ------------------------------


def _outcome_hypothesis_id(store: EvidenceStore, ticker: str) -> str | None:
    row = store.conn.execute(
        "SELECT hypothesis_id FROM order_outcomes WHERE ticker = ?", (ticker,)
    ).fetchone()
    return None if row is None else row["hypothesis_id"]


def test_placed_order_is_stamped_with_matching_hypothesis(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed(store, "AAA", CatalystType.TRIAL_READOUT)
    set_autotrade_state(store, enabled=True, mc_gate_passed=True)
    hyp = _compiled(CatalystType.TRIAL_READOUT, floor=True)
    # The FK requires the structure to exist in the store (in the real loop the
    # active population is loaded from there); persist it before attributing.
    upsert_hypothesis(
        store,
        hypothesis_id=hyp.hypothesis_id,
        name="floored trial readout",
        thesis="t",
        edge_source="catalyst_base_rate",
        catalyst_gated=True,
        origin="llm",
        generation=0,
        parent_id=None,
        structure_features=list(hyp.structure_features),
        route="catalyst_discovery",
        created_at=TODAY.isoformat(),
    )
    report = run_autotrade_cycle(
        store,
        _FakeBroker(),
        config=AutotradeConfig(enabled=True),
        today=TODAY,
        overlay={"AAA": _DEPLOY},
        active_hypotheses=[hyp],
    )
    assert len(report.placed) == 1
    assert _outcome_hypothesis_id(store, "AAA") == hyp.hypothesis_id
    store.close()


def test_placed_order_unattributed_when_no_structure_matches(tmp_path) -> None:  # type: ignore[no-untyped-def]
    # Same BIOTECH track (so it is discovered) but a different exact type -> placed,
    # but hypothesis_id stays NULL (teaches catalyst priors, not structure edge).
    store = _store(tmp_path)
    _seed(store, "AAA", CatalystType.TRIAL_READOUT)
    set_autotrade_state(store, enabled=True, mc_gate_passed=True)
    report = run_autotrade_cycle(
        store,
        _FakeBroker(),
        config=AutotradeConfig(enabled=True),
        today=TODAY,
        overlay={"AAA": _DEPLOY},
        active_hypotheses=[_compiled(CatalystType.PDUFA)],
    )
    assert len(report.placed) == 1
    assert _outcome_hypothesis_id(store, "AAA") is None
    store.close()
