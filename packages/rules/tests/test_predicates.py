"""Predicate behavior tests."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from finforge_core.enums import CatalystType, RuleSeverity, Side
from finforge_core.models.actions import ProposedAction
from finforge_core.models.facts import Catalyst
from finforge_core.models.state import TradingStateSnapshot
from finforge_rules.predicates.catalyst_window_block import CatalystWindowBlock
from finforge_rules.predicates.concentration_cap import ConcentrationCap
from finforge_rules.predicates.cooling_off import CoolingOff
from finforge_rules.predicates.invalidation_required import InvalidationRequired
from finforge_rules.predicates.never_sell_voo import NeverSellVoo
from finforge_rules.predicates.overtrading_warn import OvertradingWarn

NOW = datetime(2026, 5, 15, 12, tzinfo=UTC)


def _state(facts: list[object] | None = None) -> TradingStateSnapshot:
    return TradingStateSnapshot(
        snapshot_id="s",
        ticker="MNKD",
        as_of=NOW,
        facts=facts or [],  # type: ignore[arg-type]
    )


def _buy(
    ticker: str = "MNKD",
    rationale: str = "Buying with invalidation at 4.50.",
    target_size_pct: float | None = 0.03,
) -> ProposedAction:
    return ProposedAction(
        ticker=ticker,
        side=Side.BUY,
        target_size_pct=target_size_pct,
        rationale=rationale,
        shares=Decimal("100"),
    )


def _sell(ticker: str = "MNKD") -> ProposedAction:
    return ProposedAction(
        ticker=ticker,
        side=Side.SELL,
        target_size_pct=0.0,
        rationale="exit",
        shares=Decimal("100"),
    )


# --- R-001 NeverSellVoo --------------------------------------------------


def test_never_sell_voo_blocks_voo_sell() -> None:
    p = NeverSellVoo()
    result = p(_state(), _sell("VOO"))
    assert result.passed is False
    assert result.severity == RuleSeverity.BLOCK
    assert "R-001" in result.rule_id


def test_never_sell_voo_passes_voo_buy() -> None:
    p = NeverSellVoo()
    result = p(_state(), _buy("VOO"))
    assert result.passed is True


def test_never_sell_voo_passes_other_sell() -> None:
    p = NeverSellVoo()
    result = p(_state(), _sell("MNKD"))
    assert result.passed is True


def test_never_sell_voo_handles_lowercase_ticker() -> None:
    p = NeverSellVoo()
    result = p(_state(), _sell("voo"))
    assert result.passed is False


# --- R-002 ConcentrationCap ---------------------------------------------


def test_concentration_passes_below_default_cap() -> None:
    p = ConcentrationCap()
    result = p(_state(), _buy(target_size_pct=0.04))
    assert result.passed is True


def test_concentration_fails_above_default_cap() -> None:
    p = ConcentrationCap()
    result = p(_state(), _buy(target_size_pct=0.10))
    assert result.passed is False
    assert result.severity == RuleSeverity.WARN


def test_concentration_custom_cap() -> None:
    p = ConcentrationCap(cap_pct=0.20)
    result = p(_state(), _buy(target_size_pct=0.10))
    assert result.passed is True


def test_concentration_invalid_cap_rejected() -> None:
    with pytest.raises(ValueError):
        ConcentrationCap(cap_pct=0.0)
    with pytest.raises(ValueError):
        ConcentrationCap(cap_pct=1.5)


def test_concentration_none_size_passes() -> None:
    p = ConcentrationCap()
    result = p(_state(), _buy(target_size_pct=None))
    assert result.passed is True


# --- R-006 InvalidationRequired -----------------------------------------


def test_invalidation_required_blocks_buy_without_invalidation() -> None:
    p = InvalidationRequired()
    result = p(_state(), _buy(rationale="Looks good"))
    assert result.passed is False
    assert result.severity == RuleSeverity.BLOCK


def test_invalidation_required_passes_with_keyword() -> None:
    p = InvalidationRequired()
    result = p(_state(), _buy(rationale="Buy with INVALIDATION at 4.50"))
    assert result.passed is True


def test_invalidation_required_passes_with_metadata() -> None:
    state = TradingStateSnapshot(
        snapshot_id="s",
        ticker="MNKD",
        as_of=NOW,
        facts=[],
        metadata={"invalidation": "stop at 4.50"},
    )
    p = InvalidationRequired()
    result = p(state, _buy(rationale="Looks good"))
    assert result.passed is True


def test_invalidation_required_skips_sell() -> None:
    p = InvalidationRequired()
    result = p(_state(), _sell())
    assert result.passed is True
    assert "not applicable" in result.rationale


def test_invalidation_required_empty_metadata_does_not_pass() -> None:
    state = TradingStateSnapshot(
        snapshot_id="s",
        ticker="MNKD",
        as_of=NOW,
        facts=[],
        metadata={"invalidation": "   "},
    )
    p = InvalidationRequired()
    result = p(state, _buy(rationale="Looks good"))
    assert result.passed is False


# --- R-009 CatalystWindowBlock ------------------------------------------


def _catalyst(
    ticker: str = "MNKD",
    days: int = 3,
    binary: bool = True,
) -> Catalyst:
    return Catalyst(
        ticker=ticker,
        source="biopharmcatalyst:scrape",
        fetched_at=NOW,
        observed_at=NOW,
        catalyst_type=CatalystType.PDUFA,
        expected_date=NOW.date() + timedelta(days=days),
        binary=binary,
        notes="Test catalyst",
    )


def test_catalyst_window_blocks_within_seven_days() -> None:
    p = CatalystWindowBlock()
    state = _state(facts=[_catalyst(days=3)])
    result = p(state, _buy())
    assert result.passed is False


def test_catalyst_window_passes_outside_window() -> None:
    p = CatalystWindowBlock()
    state = _state(facts=[_catalyst(days=30)])
    result = p(state, _buy())
    assert result.passed is True


def test_catalyst_window_ignores_non_binary() -> None:
    p = CatalystWindowBlock()
    state = _state(facts=[_catalyst(days=3, binary=False)])
    result = p(state, _buy())
    assert result.passed is True


def test_catalyst_window_ignores_other_ticker() -> None:
    p = CatalystWindowBlock()
    state = _state(facts=[_catalyst(ticker="OTHR", days=3)])
    result = p(state, _buy(ticker="MNKD"))
    assert result.passed is True


def test_catalyst_window_skips_non_buy() -> None:
    p = CatalystWindowBlock()
    state = _state(facts=[_catalyst(days=1)])
    result = p(state, _sell())
    assert result.passed is True


def test_catalyst_window_invalid_window_rejected() -> None:
    with pytest.raises(ValueError):
        CatalystWindowBlock(window_days=-1)


def test_catalyst_window_ignores_catalysts_without_date() -> None:
    cat = Catalyst(
        ticker="MNKD",
        source="x",
        fetched_at=NOW,
        observed_at=NOW,
        catalyst_type=CatalystType.PDUFA,
        expected_date=None,
        binary=True,
    )
    p = CatalystWindowBlock()
    result = p(_state(facts=[cat]), _buy())
    assert result.passed is True


def test_catalyst_window_today_is_within_window() -> None:
    p = CatalystWindowBlock()
    state = _state(facts=[_catalyst(days=0)])
    result = p(state, _buy())
    assert result.passed is False


# --- R-011 CoolingOff (stub) --------------------------------------------


def test_cooling_off_always_passes() -> None:
    p = CoolingOff()
    result = p(_state(), _buy())
    assert result.passed is True
    assert "stub" in result.rationale


def test_cooling_off_severity_is_block() -> None:
    p = CoolingOff()
    result = p(_state(), _buy())
    assert result.severity == RuleSeverity.BLOCK


# --- R-012 OvertradingWarn (stub) ---------------------------------------


def test_overtrading_always_passes() -> None:
    p = OvertradingWarn()
    result = p(_state(), _buy())
    assert result.passed is True
    assert "stub" in result.rationale


def test_overtrading_severity_is_warn() -> None:
    p = OvertradingWarn()
    result = p(_state(), _buy())
    assert result.severity == RuleSeverity.WARN


def test_catalyst_window_use_explicit_date() -> None:
    """Cover branch: predicate works with a real `date` value (no off-by-one)."""
    p = CatalystWindowBlock()
    state = TradingStateSnapshot(
        snapshot_id="s",
        ticker="MNKD",
        as_of=datetime(2026, 5, 15, 0, tzinfo=UTC),
        facts=[
            Catalyst(
                ticker="MNKD",
                source="x",
                fetched_at=NOW,
                observed_at=NOW,
                catalyst_type=CatalystType.PDUFA,
                expected_date=date(2026, 5, 22),  # exactly 7 days away
                binary=True,
            )
        ],
    )
    result = p(state, _buy())
    # 7 days away is within 7-day window (inclusive)
    assert result.passed is False
