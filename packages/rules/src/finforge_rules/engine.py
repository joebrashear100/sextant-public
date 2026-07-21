"""Rules engine — registers predicates and evaluates them against (state, action).

Each predicate is a callable:

    def predicate(state: TradingStateSnapshot, action: ProposedAction) -> RuleCheckResult

The engine yields `RuleCheck` records (the persisted core model) so callers can
write them to the evidence store unchanged.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from finforge_core.enums import RuleSeverity
from finforge_core.logging import get_logger
from finforge_core.models.actions import ProposedAction, RuleCheck
from finforge_core.models.state import TradingStateSnapshot
from pydantic import BaseModel, ConfigDict, Field

logger = get_logger("rules.engine")


class RuleCheckResult(BaseModel):
    """Outcome of a single predicate evaluation.

    Same shape as `finforge_core.models.actions.RuleCheck` but constructed
    inside a predicate (the engine adapts it via `to_rule_check`).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    rule_check_id: str
    rule_id: str = Field(pattern=r"^R-\d{3,4}$")
    rule_name: str
    severity: RuleSeverity
    passed: bool
    rationale: str


class Predicate(Protocol):
    """Callable signature every predicate implements."""

    rule_id: str
    rule_name: str

    def __call__(self, state: TradingStateSnapshot, action: ProposedAction) -> RuleCheckResult: ...


def to_rule_check(result: RuleCheckResult) -> RuleCheck:
    """Adapt a predicate's `RuleCheckResult` to the persisted `RuleCheck`."""
    return RuleCheck(
        rule_check_id=result.rule_check_id,
        rule_id=result.rule_id,
        rule_name=result.rule_name,
        severity=result.severity,
        passed=result.passed,
        rationale=result.rationale,
    )


class RuleEngine:
    """Holds a list of predicates and evaluates them in registration order."""

    def __init__(self) -> None:
        self._predicates: list[Predicate] = []

    def register(self, predicate: Predicate) -> None:
        """Register a predicate. Duplicate rule_ids are allowed but flagged."""
        existing = {p.rule_id for p in self._predicates}
        if predicate.rule_id in existing:
            logger.warning(
                "predicate_duplicate_rule_id",
                rule_id=predicate.rule_id,
                rule_name=predicate.rule_name,
            )
        self._predicates.append(predicate)

    @property
    def predicates(self) -> Sequence[Predicate]:
        return tuple(self._predicates)

    def evaluate(self, state: TradingStateSnapshot, action: ProposedAction) -> list[RuleCheck]:
        """Run every registered predicate; collect results as RuleChecks."""
        checks: list[RuleCheck] = []
        for predicate in self._predicates:
            result = predicate(state, action)
            checks.append(to_rule_check(result))
        logger.info(
            "rules_evaluated",
            ticker=action.ticker,
            count=len(checks),
            blocking=sum(1 for c in checks if not c.passed and c.severity == RuleSeverity.BLOCK),
        )
        return checks


def default_engine() -> RuleEngine:
    """Build a `RuleEngine` with every shipped predicate registered.

    Predicate imports are deferred to break the engine <-> predicates cycle:
    predicates import `RuleCheckResult` from this module.
    """
    from finforge_rules.predicates.catalyst_window_block import (  # noqa: PLC0415
        CatalystWindowBlock,
    )
    from finforge_rules.predicates.concentration_cap import (  # noqa: PLC0415
        ConcentrationCap,
    )
    from finforge_rules.predicates.cooling_off import CoolingOff  # noqa: PLC0415
    from finforge_rules.predicates.invalidation_required import (  # noqa: PLC0415
        InvalidationRequired,
    )
    from finforge_rules.predicates.never_sell_voo import NeverSellVoo  # noqa: PLC0415
    from finforge_rules.predicates.overtrading_warn import (  # noqa: PLC0415
        OvertradingWarn,
    )

    engine = RuleEngine()
    engine.register(NeverSellVoo())
    engine.register(ConcentrationCap())
    engine.register(InvalidationRequired())
    engine.register(CatalystWindowBlock())
    engine.register(CoolingOff())
    engine.register(OvertradingWarn())
    return engine
