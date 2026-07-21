"""Tests for v2.0 asymmetric scorecard persistence + the decision mapping."""

from __future__ import annotations

from datetime import UTC, datetime

from finforge_core.enums import Recommendation as RecommendationDecision
from finforge_orchestration.graphs.mvp import decision_from_asymmetric
from finforge_orchestration.persistence import write_asymmetric_scorecard
from finforge_scorer.asymmetric import AsymmetricInputs, AsymmetricScorecard, score_asymmetric
from finforge_store.db import EvidenceStore
from finforge_store.queries.asymmetric import (
    get_asymmetric_scorecard,
    latest_asymmetric_for_ticker,
)

TODAY = datetime(2026, 6, 30, 12, tzinfo=UTC)


def _deployable_card(ticker: str = "WIN") -> AsymmetricScorecard:
    return score_asymmetric(
        AsymmetricInputs(
            ticker=ticker,
            p_favorable=0.92,
            structural_floor_pct=0.45,
            mispricing_source="unrelated",
            catalyst_days_out=120,
            has_independent_precedent=True,
            has_primary_evidence=True,
            has_secondary_evidence=True,
            has_institutional_tailwind=True,
            has_alignment_signal=True,
            kelly_fraction=0.6,
            avg_dollar_volume=50_000_000.0,
        )
    )


def _half_card(ticker: str = "HALF") -> AsymmetricScorecard:
    # 7/12: floor + P tier-2 + a few binaries; deployable at half.
    return score_asymmetric(
        AsymmetricInputs(
            ticker=ticker,
            p_favorable=0.80,
            structural_floor_pct=0.45,
            catalyst_days_out=120,
            has_independent_precedent=True,
            has_primary_evidence=True,
            has_institutional_tailwind=True,
            avg_dollar_volume=50_000_000.0,
        )
    )


def test_decision_full_is_strong_buy() -> None:
    card = _deployable_card()
    assert card.deployable and card.deploy_band == "full"
    decision, size = decision_from_asymmetric(card, account_equity_usd=100_000.0)
    assert decision == RecommendationDecision.STRONG_BUY
    assert size == 0.02  # $2,000 band high / $100k


def test_decision_half_is_buy() -> None:
    card = _half_card()
    assert card.deployable and card.deploy_band == "half"
    decision, size = decision_from_asymmetric(card, account_equity_usd=100_000.0)
    assert decision == RecommendationDecision.BUY
    assert size is not None and size > 0


def test_decision_disqualified_is_avoid() -> None:
    # No floor + P below near-certainty -> Stage-3 DQ#1; not deployable.
    card = score_asymmetric(
        AsymmetricInputs(
            ticker="DQ", p_favorable=0.50, catalyst_days_out=120, avg_dollar_volume=50_000_000.0
        )
    )
    decision, size = decision_from_asymmetric(card, account_equity_usd=100_000.0)
    assert decision == RecommendationDecision.AVOID
    assert size is None


def test_write_and_read_round_trip(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = EvidenceStore(tmp_path / "evidence.db")
    card = _deployable_card("RND")
    write_asymmetric_scorecard(store, card, run_id="r1", correlation_id="c1", run_at=TODAY)
    got = get_asymmetric_scorecard(store, "r1")
    assert got is not None
    assert got["ticker"] == "RND"
    assert got["total_points"] == 12
    assert got["deployable"] == 1
    assert len(got["criteria"]) == 10  # criteria 1..10
    assert len(got["gates"]) == 9  # 4 filters + 5 disqualifiers
    assert latest_asymmetric_for_ticker(store, "RND")["run_id"] == "r1"
    store.close()


def test_write_is_idempotent_on_run_id(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = EvidenceStore(tmp_path / "evidence.db")
    card = _deployable_card("IDEM")
    write_asymmetric_scorecard(store, card, run_id="r1", run_at=TODAY)
    write_asymmetric_scorecard(store, card, run_id="r1", run_at=TODAY)
    n = store.conn.execute(
        "SELECT COUNT(*) AS c FROM asymmetric_criterion_points WHERE run_id = 'r1'"
    ).fetchone()["c"]
    assert n == 10  # not doubled
    store.close()


def test_migration_is_idempotent(tmp_path) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "evidence.db"
    EvidenceStore(path).close()
    store = EvidenceStore(path)  # second open re-runs _migrate; must not error
    tables = {
        r["name"]
        for r in store.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'asymmetric%'"
        ).fetchall()
    }
    assert tables == {
        "asymmetric_scorecard_runs",
        "asymmetric_criterion_points",
        "asymmetric_gates",
    }
    store.close()
