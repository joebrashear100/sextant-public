"""R-001 — never sell VOO. Absolute block.

Blocks any sell of VOO. No override.
"""

from __future__ import annotations

import uuid

from finforge_core.enums import RuleSeverity, Side
from finforge_core.models.actions import ProposedAction
from finforge_core.models.state import TradingStateSnapshot

from finforge_rules.engine import RuleCheckResult


class NeverSellVoo:
    """Predicate for R-001."""

    rule_id = "R-001"
    rule_name = "never_sell_voo"

    def __call__(self, state: TradingStateSnapshot, action: ProposedAction) -> RuleCheckResult:
        is_voo_sell = action.ticker.upper() == "VOO" and action.side == Side.SELL
        passed = not is_voo_sell
        rationale = (
            "Action does not sell VOO." if passed else "R-001 blocks any sell of VOO. No override."
        )
        return RuleCheckResult(
            rule_check_id=str(uuid.uuid4()),
            rule_id=self.rule_id,
            rule_name=self.rule_name,
            severity=RuleSeverity.BLOCK,
            passed=passed,
            rationale=rationale,
        )
