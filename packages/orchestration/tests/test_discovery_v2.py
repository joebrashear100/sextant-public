"""Tests for v2.0 asymmetric discovery: fact-derivation + screening."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from finforge_core.enums import CatalystType
from finforge_core.models.facts import (
    Catalyst,
    FundamentalMetric,
    InsiderTransaction,
    Quote,
    TrialUpdate,
)
from finforge_orchestration.derivation import nearest_binary_catalyst_type
from finforge_orchestration.discovery_v2 import (
    _derive_from_facts,
    derive_asymmetric_inputs,
    discover_binary_trades_v2,
    render_v2_report,
)
from finforge_orchestration.recalibration import recalibrate_priors
from finforge_store.db import EvidenceStore
from finforge_store.queries.facts import find_facts_by_ticker
from finforge_store.queries.learned_priors import learned_prior_for
from finforge_store.writers.facts import write_fact
from finforge_store.writers.learned_priors import upsert_learned_prior
from finforge_store.writers.orders import write_order
from finforge_store.writers.outcomes import record_prediction, set_catalyst_resolution

TODAY = datetime(2026, 6, 30, 12, tzinfo=UTC)


def _store(tmp_path):  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def _seed(store: EvidenceStore, ticker: str, *, price: float, volume: int, day: date) -> None:
    write_fact(
        store,
        Catalyst(
            ticker=ticker,
            source="clinicaltrials:gov",
            fetched_at=TODAY,
            observed_at=TODAY,
            catalyst_type=CatalystType.TRIAL_READOUT,
            expected_date=day,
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
            price=Decimal(str(price)),
            volume=volume,
        ),
    )


def _fund(ticker: str, name: str, value: float) -> FundamentalMetric:
    return FundamentalMetric(
        ticker=ticker,
        source="fundamentals:test",
        fetched_at=TODAY,
        observed_at=TODAY,
        metric_name=name,
        metric_value=value,
        period="latest",
    )


def test_derives_dollar_volume_from_quote(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed(store, "AAA", price=10.0, volume=2_000_000, day=date(2026, 9, 1))
    report = discover_binary_trades_v2(store, today=TODAY)
    card = report.candidates[0].scorecard
    adv = next(f for f in card.operational_filters if f.id == 2)
    assert adv.triggered is True  # $20M ADV ≥ $5M
    store.close()


def test_low_dollar_volume_is_filtered(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed(store, "THIN", price=1.10, volume=15_000, day=date(2026, 9, 1))  # ~$16k ADV
    report = discover_binary_trades_v2(store, today=TODAY)
    card = report.candidates[0].scorecard
    assert card.filters_passed is False
    assert card.deployable is False
    assert any(f.id == 2 and not f.triggered for f in card.operational_filters)
    store.close()


def test_default_mechanical_only_is_disqualified(tmp_path) -> None:  # type: ignore[no-untyped-def]
    # Liquid name, but no floor + unknown P (0.50) → Stage-3 DQ#1 fires.
    store = _store(tmp_path)
    _seed(store, "LIQ", price=50.0, volume=1_000_000, day=date(2026, 9, 1))
    report = discover_binary_trades_v2(store, today=TODAY)
    card = report.candidates[0].scorecard
    assert card.filters_passed is True
    assert card.disqualified is True
    assert card.deployable is False
    assert len(report.deployable) == 0
    store.close()


def test_alignment_signal_from_large_insider_buy(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed(store, "BUY", price=50.0, volume=1_000_000, day=date(2026, 9, 1))
    write_fact(
        store,
        InsiderTransaction(
            ticker="BUY",
            source="finnhub:insider",
            fetched_at=TODAY,
            observed_at=TODAY,
            insider_name="CEO",
            transaction_type="buy",
            shares=50_000,
            price_per_share=Decimal("50"),
            transaction_date=TODAY.date(),
        ),
    )
    inputs = derive_asymmetric_inputs(
        store,
        next(iter(discover_binary_trades_v2(store, today=TODAY).candidates)).catalyst,
        today=TODAY,
    )
    assert inputs.has_alignment_signal is True  # $2.5M buy ≥ $1M
    store.close()


def test_overlay_supplies_thesis_and_clears_bar(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed(store, "WIN", price=50.0, volume=1_000_000, day=date(2026, 9, 1))  # T-63d, $50M ADV
    overlay = {
        "WIN": {
            "p_favorable": 0.88,
            "structural_floor_pct": 0.45,
            "mispricing_source": "unrelated",
            "has_independent_precedent": True,
            "has_primary_evidence": True,
            "has_secondary_evidence": True,
            "has_institutional_tailwind": True,
            "has_alignment_signal": True,
            "kelly_fraction": 0.6,
        }
    }
    report = discover_binary_trades_v2(store, today=TODAY, overlay=overlay)
    card = report.candidates[0].scorecard
    assert card.disqualified is False
    assert card.deployable is True
    assert card.total_points >= 9
    assert len(report.deployable) == 1
    store.close()


def test_judge_floor_and_upside_reach_both_legs(tmp_path) -> None:  # type: ignore[no-untyped-def]
    # Case B: no hard cash/shares floor in the facts, so the floor and the upside
    # can only come from the judge overlay. Both legs must land in the inputs, or
    # the name is silently dropped from Kelly sizing / the MC gate / predicted EV.
    store = _store(tmp_path)
    _seed(store, "BIO", price=20.0, volume=1_000_000, day=date(2026, 9, 1))
    overlay = {
        "BIO": {
            "p_favorable": 0.70,
            "structural_floor_pct": 0.40,  # judge-estimated; no hard cash data seeded
            "upside_to_target_pct": 1.20,  # judge-estimated approval pop
        }
    }
    catalyst = next(iter(discover_binary_trades_v2(store, today=TODAY).candidates)).catalyst
    inputs = derive_asymmetric_inputs(store, catalyst, today=TODAY, overlay=overlay)
    assert inputs.structural_floor_pct == 0.40
    assert inputs.upside_to_target_pct == 1.20
    assert inputs.downside_to_floor_pct == pytest.approx(0.60)  # derived: 1 - 0.40
    store.close()


def test_hard_floor_wins_over_judge_floor(tmp_path) -> None:  # type: ignore[no-untyped-def]
    # When hard fundamentals give a floor it is authoritative: the judge's overlay
    # floor does not override it, and scoring and sizing read the same number.
    # cash/share / price = $5 / $20 = 0.25 -> downside 0.75.
    store = _store(tmp_path)
    _seed(store, "HARD", price=20.0, volume=1_000_000, day=date(2026, 9, 1))
    write_fact(store, _fund("HARD", "cash", 500_000_000))
    write_fact(store, _fund("HARD", "shares_outstanding", 100_000_000))
    overlay = {"HARD": {"structural_floor_pct": 0.80}}  # judge disagrees; hard wins
    catalyst = next(iter(discover_binary_trades_v2(store, today=TODAY).candidates)).catalyst
    inputs = derive_asymmetric_inputs(store, catalyst, today=TODAY, overlay=overlay)
    assert inputs.structural_floor_pct == 0.25
    assert inputs.downside_to_floor_pct == pytest.approx(0.75)
    store.close()


def test_ranking_deployable_first(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed(store, "AAA", price=50.0, volume=1_000_000, day=date(2026, 9, 1))
    _seed(store, "BBB", price=50.0, volume=1_000_000, day=date(2026, 9, 1))
    overlay = {
        "BBB": {
            "p_favorable": 0.88,
            "structural_floor_pct": 0.45,
            "mispricing_source": "unrelated",
            "has_independent_precedent": True,
            "has_primary_evidence": True,
            "has_secondary_evidence": True,
            "has_institutional_tailwind": True,
            "has_alignment_signal": True,
            "kelly_fraction": 0.6,
        }
    }
    report = discover_binary_trades_v2(store, today=TODAY, overlay=overlay)
    assert report.candidates[0].ticker == "BBB"  # deployable ranks first
    assert report.candidates[0].scorecard.deployable is True
    store.close()


def test_render_reports_zero_deployable(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed(store, "AAA", price=50.0, volume=1_000_000, day=date(2026, 9, 1))
    md = render_v2_report(discover_binary_trades_v2(store, today=TODAY))
    assert "v2.0 Asymmetric Scorecard" in md
    assert "0 deployable" in md
    assert md.endswith("\n")
    store.close()


def _trial(ticker: str, *, phase: str) -> TrialUpdate:
    return TrialUpdate(
        ticker=ticker,
        source="ctgov:test",
        fetched_at=TODAY,
        observed_at=TODAY,
        nct_id="NCT01234567",
        indication="unknown-indication",  # forces the (phase, default) base rate
        phase=phase,  # type: ignore[arg-type]
        status="active",
    )


def test_derivation_prefers_learned_prior_over_literature(tmp_path) -> None:  # type: ignore[no-untyped-def]
    # A TRIAL_READOUT catalyst is seeded (key "trial_readout"). A learned prior for
    # that type must become the BASE p_favorable, ahead of the literature prior.
    store = _store(tmp_path)
    _seed(store, "LRN", price=50.0, volume=1_000_000, day=date(2026, 9, 1))
    write_fact(store, _trial("LRN", phase="Phase 2"))  # literature prior would be 0.30
    upsert_learned_prior(
        store,
        catalyst_type="trial_readout",
        n_resolved=12,
        n_favorable=9,
        prior_mean=0.50,
        posterior_p=0.77,
        updated_at="2026-06-30T00:00:00+00:00",
    )
    inputs = _derive_from_facts(store, "LRN", catalyst_days_out=63, today=TODAY)
    assert inputs.p_favorable == 0.77  # learned prior wins over the 0.30 literature prior
    store.close()


def test_derivation_falls_back_to_literature_prior_when_unlearned(tmp_path) -> None:  # type: ignore[no-untyped-def]
    # No learned_priors row for this type -> the literature prior stands.
    store = _store(tmp_path)
    _seed(store, "LIT", price=50.0, volume=1_000_000, day=date(2026, 9, 1))
    write_fact(store, _trial("LIT", phase="Phase 2"))  # Phase-2 default base rate = 0.30
    assert learned_prior_for(store, "trial_readout") is None  # nothing learned yet
    inputs = _derive_from_facts(store, "LIT", catalyst_days_out=63, today=TODAY)
    assert inputs.p_favorable == pytest.approx(0.30)
    store.close()


def test_derivation_defaults_to_half_with_no_prior_at_all(tmp_path) -> None:  # type: ignore[no-untyped-def]
    # No learned row and no TrialUpdate -> neither prior source fires -> 0.50.
    store = _store(tmp_path)
    _seed(store, "NIL", price=50.0, volume=1_000_000, day=date(2026, 9, 1))
    inputs = _derive_from_facts(store, "NIL", catalyst_days_out=63, today=TODAY)
    assert inputs.p_favorable == 0.50
    store.close()


def test_catalyst_type_key_roundtrips_write_to_derivation_lookup(tmp_path) -> None:  # type: ignore[no-untyped-def]
    # CRITICAL key-consistency: the string a graded outcome persisted for
    # catalyst_type (write side, via order_prediction from a BinaryCatalyst) must
    # be the SAME string the derivation looks the learned prior up under (read
    # side, from a Catalyst fact's catalyst_type). Both funnel through the
    # CatalystType StrEnum .value, so the round-trip must hit.
    store = _store(tmp_path)

    # Read side: seed a MERGER_CLOSE binary catalyst fact for the ticker and take
    # the exact type string the derivation would key on.
    write_fact(
        store,
        Catalyst(
            ticker="RTP",
            source="edgar:test",
            fetched_at=TODAY,
            observed_at=TODAY,
            catalyst_type=CatalystType.MERGER_CLOSE,
            expected_date=date(2026, 9, 1),
            binary=True,
        ),
    )
    facts = find_facts_by_ticker(store, "RTP", limit=50)
    read_key = nearest_binary_catalyst_type(facts)
    assert read_key == "merger_close"

    # Write side: persist a graded outcome whose catalyst_type is the value stored
    # by order_prediction (a BinaryCatalyst.catalyst_type; the fact payload's
    # catalyst_type string), then learn from it.
    write_order(
        store,
        order_id="rtp-1",
        client_order_id="c-rtp-1",
        broker_order_id="b-rtp-1",
        ticker="RTP",
        side="buy",
        notional_usd=1000,
        status="accepted",
        submitted_at="2026-06-01T10:00:00+00:00",
    )
    write_key = str(CatalystType.MERGER_CLOSE)
    assert write_key == read_key  # the two sides agree by construction
    for i in range(5):  # >= MIN_SAMPLE so a prior is published
        oid = f"rtp-fav-{i}"
        write_order(
            store,
            order_id=oid,
            client_order_id=f"c-{oid}",
            broker_order_id=f"b-{oid}",
            ticker="RTP",
            side="buy",
            notional_usd=1000,
            status="accepted",
            submitted_at="2026-06-01T10:00:00+00:00",
        )
        record_prediction(
            store,
            order_id=oid,
            ticker="RTP",
            asym_run_id=None,
            predicted_p=0.85,
            upside_to_target_pct=0.8,
            downside_to_floor_pct=0.5,
            predicted_ev_pct=60.5,
            total_points=8,
            catalyst_type=write_key,
            catalyst_expected_date="2026-09-01",
            criteria=[(1, "p_favorable", 3, 3)],
        )
        set_catalyst_resolution(
            store, order_id=oid, resolution="favorable", reconciled_at="2026-06-30T00:00:00+00:00"
        )

    recalibrate_priors(store, now=TODAY)
    # The derivation's read key finds the prior written under the outcome's key.
    assert learned_prior_for(store, read_key) is not None
    store.close()
