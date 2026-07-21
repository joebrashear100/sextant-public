"""Rules engine — registration + evaluation tests."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from finforge_core.enums import RuleSeverity, Side
from finforge_core.models.actions import ProposedAction, RuleCheck
from finforge_core.models.state import TradingStateSnapshot
from finforge_rules.engine import (
    RuleCheckResult,
    RuleEngine,
    default_engine,
    to_rule_check,
)


def _state() -> TradingStateSnapshot:
    return TradingStateSnapshot(
        snapshot_id="s",
        ticker="MNKD",
        as_of=datetime(2026, 5, 15, 12, tzinfo=UTC),
        facts=[],
    )


def _action() -> ProposedAction:
    return ProposedAction(
        ticker="MNKD",
        side=Side.BUY,
        target_size_pct=0.03,
        rationale="Buying with invalidation at 4.50.",
        shares=Decimal("100"),
    )


class _AlwaysPasses:
    rule_id = "R-999"
    rule_name = "always_passes"

    def __call__(self, state: TradingStateSnapshot, action: ProposedAction) -> RuleCheckResult:
        return RuleCheckResult(
            rule_check_id=str(uuid.uuid4()),
            rule_id=self.rule_id,
            rule_name=self.rule_name,
            severity=RuleSeverity.ADVISORY,
            passed=True,
            rationale="ok",
        )


class _AlwaysBlocks:
    rule_id = "R-998"
    rule_name = "always_blocks"

    def __call__(self, state: TradingStateSnapshot, action: ProposedAction) -> RuleCheckResult:
        return RuleCheckResult(
            rule_check_id=str(uuid.uuid4()),
            rule_id=self.rule_id,
            rule_name=self.rule_name,
            severity=RuleSeverity.BLOCK,
            passed=False,
            rationale="nope",
        )


def test_engine_starts_empty() -> None:
    engine = RuleEngine()
    assert engine.predicates == ()
    assert engine.evaluate(_state(), _action()) == []


def test_register_appends_predicate() -> None:
    engine = RuleEngine()
    p = _AlwaysPasses()
    engine.register(p)
    assert engine.predicates == (p,)


def test_evaluate_returns_one_check_per_predicate() -> None:
    engine = RuleEngine()
    engine.register(_AlwaysPasses())
    engine.register(_AlwaysBlocks())
    checks = engine.evaluate(_state(), _action())
    assert len(checks) == 2
    assert all(isinstance(c, RuleCheck) for c in checks)
    rule_ids = [c.rule_id for c in checks]
    assert rule_ids == ["R-999", "R-998"]


def test_default_engine_registers_all_six() -> None:
    engine = default_engine()
    rule_ids = {p.rule_id for p in engine.predicates}
    assert rule_ids == {"R-001", "R-002", "R-006", "R-009", "R-011", "R-012"}


def test_to_rule_check_preserves_fields() -> None:
    rcr = RuleCheckResult(
        rule_check_id="abc",
        rule_id="R-001",
        rule_name="never_sell_voo",
        severity=RuleSeverity.BLOCK,
        passed=True,
        rationale="ok",
    )
    rc = to_rule_check(rcr)
    assert rc.rule_check_id == "abc"
    assert rc.rule_id == "R-001"
    assert rc.severity == RuleSeverity.BLOCK
    assert rc.passed is True
    assert rc.overridden is False


def test_duplicate_rule_id_is_logged_not_raised() -> None:
    engine = RuleEngine()
    engine.register(_AlwaysPasses())
    # Same rule_id again — engine should accept and just log.
    engine.register(_AlwaysPasses())
    assert len(engine.predicates) == 2


def test_evaluate_each_check_has_unique_id() -> None:
    engine = default_engine()
    state = _state()
    action = _action()
    checks = engine.evaluate(state, action)
    ids = [c.rule_check_id for c in checks]
    assert len(ids) == len(set(ids))


def test_invalid_rule_id_pattern_rejected() -> None:
    with pytest.raises(ValueError):
        RuleCheckResult(
            rule_check_id="x",
            rule_id="bad-id",  # does not match ^R-\d{3,4}$
            rule_name="bad",
            severity=RuleSeverity.ADVISORY,
            passed=True,
            rationale="r",
        )
