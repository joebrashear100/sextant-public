"""R-011 — cooling-off period after >5% single-trade loss.

Stub: always passes. Real implementation requires recent trade history
keyed by realized P&L; planned for Phase 3.
"""

from __future__ import annotations

import uuid

from finforge_core.enums import RuleSeverity
from finforge_core.models.actions import ProposedAction
from finforge_core.models.state import TradingStateSnapshot

from finforge_rules.engine import RuleCheckResult


class CoolingOff:
    """Predicate for R-011 (stub)."""

    rule_id = "R-011"
    rule_name = "cooling_off"

    def __call__(self, state: TradingStateSnapshot, action: ProposedAction) -> RuleCheckResult:
        return RuleCheckResult(
            rule_check_id=str(uuid.uuid4()),
            rule_id=self.rule_id,
            rule_name=self.rule_name,
            severity=RuleSeverity.BLOCK,
            passed=True,
            rationale=(
                "R-011 stub: cooling-off check requires trade history not yet "
                "available in state. Auto-pass."
            ),
        )
