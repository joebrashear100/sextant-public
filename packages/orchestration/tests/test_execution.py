"""Tests for execution plumbing: sizing a deployable scorecard into an order."""

from __future__ import annotations

from decimal import Decimal

import pytest
from finforge_orchestration.execution import (
    BrokerAdapter,
    ExitPlan,
    NotDeployableError,
    OrderIntent,
    OrderResult,
    plan_entry,
    submit_entry,
)
from finforge_scorer.asymmetric import AsymmetricInputs, AsymmetricScorecard, score_asymmetric


def _deployable_card(ticker: str = "WIN") -> AsymmetricScorecard:
    """A perfect 12/12 card: full-size deployable, band $1,800-$2,000."""
    card = score_asymmetric(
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
    assert card.deployable is True
    return card


def _disqualified_card(ticker: str = "DQ") -> AsymmetricScorecard:
    """Liquid name, no floor, unknown P -> Stage-3 DQ#1; not deployable."""
    card = score_asymmetric(
        AsymmetricInputs(
            ticker=ticker,
            p_favorable=0.50,
            catalyst_days_out=120,
            avg_dollar_volume=50_000_000.0,
        )
    )
    assert card.deployable is False
    return card


class _FakeBroker:
    """Records submitted intents and acks them like a paper broker would."""

    def __init__(self) -> None:
        self.submitted: list[OrderIntent] = []

    def submit(self, intent: OrderIntent) -> OrderResult:
        self.submitted.append(intent)
        return OrderResult(
            client_order_id=intent.client_order_id,
            broker_order_id="paper-0001",
            ticker=intent.ticker,
            submitted_notional_usd=intent.notional_usd,
            status="accepted",
        )


def test_plan_entry_sizes_to_band_top_under_position_cap() -> None:
    card = _deployable_card()
    intent = plan_entry(card, account_equity_usd=100_000.0, client_order_id="t-1")
    # band high is $2,000 and the position cap is $2,000, so both agree here.
    assert intent.notional_usd == 2_000
    assert intent.deploy_band == "full"
    assert intent.side == "buy"
    assert intent.rubric_points == 12
    assert intent.client_order_id == "t-1"


def test_plan_entry_respects_equity_cap_on_small_account() -> None:
    card = _deployable_card()
    # $4,000 equity * 25% = $1,000 cap, which binds below the $2,000 band top.
    intent = plan_entry(card, account_equity_usd=4_000.0, client_order_id="t-2")
    assert intent.notional_usd == 1_000


def test_plan_entry_refuses_non_deployable_card() -> None:
    card = _disqualified_card()
    with pytest.raises(NotDeployableError):
        plan_entry(card, account_equity_usd=100_000.0, client_order_id="t-3")


def test_plan_entry_rejects_non_positive_equity() -> None:
    card = _deployable_card()
    with pytest.raises(ValueError, match="must be positive"):
        plan_entry(card, account_equity_usd=0.0, client_order_id="t-4")


def test_plan_entry_rejects_equity_cap_that_rounds_to_zero() -> None:
    card = _deployable_card()
    # $1 * 25% rounds down to $0 of headroom.
    with pytest.raises(ValueError, match="no room to size"):
        plan_entry(card, account_equity_usd=1.0, client_order_id="t-5")


def test_plan_entry_limit_order_requires_price() -> None:
    card = _deployable_card()
    with pytest.raises(ValueError, match="limit_price is required"):
        plan_entry(
            card,
            account_equity_usd=100_000.0,
            client_order_id="t-6",
            order_type="limit",
        )
    ok = plan_entry(
        card,
        account_equity_usd=100_000.0,
        client_order_id="t-6b",
        order_type="limit",
        limit_price=Decimal("12.34"),
    )
    assert ok.order_type == "limit"
    assert ok.limit_price == Decimal("12.34")


def test_exit_plan_encodes_the_post_catalyst_rules() -> None:
    intent = plan_entry(_deployable_card(), account_equity_usd=100_000.0, client_order_id="t-7")
    assert isinstance(intent.exit_plan, ExitPlan)
    assert intent.exit_plan.scale_out_low_pct == 0.50
    assert intent.exit_plan.scale_out_high_pct == 0.75
    assert intent.exit_plan.exit_all_on_rejection is True


def test_submit_entry_routes_a_deployable_card_to_the_broker() -> None:
    broker = _FakeBroker()
    assert isinstance(broker, BrokerAdapter)  # structural conformance
    result = submit_entry(
        _deployable_card("ABC"),
        broker,
        account_equity_usd=100_000.0,
        client_order_id="t-8",
    )
    assert len(broker.submitted) == 1
    assert broker.submitted[0].ticker == "ABC"
    assert result.status == "accepted"
    assert result.submitted_notional_usd == 2_000


def test_submit_entry_never_sends_a_non_deployable_card() -> None:
    broker = _FakeBroker()
    with pytest.raises(NotDeployableError):
        submit_entry(
            _disqualified_card(),
            broker,
            account_equity_usd=100_000.0,
            client_order_id="t-9",
        )
    assert broker.submitted == []
