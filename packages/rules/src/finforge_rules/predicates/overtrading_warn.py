"""R-012 — overtrading warn: 30-day trade count vs baseline.

Stub: always passes. Real implementation requires 30-day trade history
and a baseline metric; planned for Phase 3.
"""

from __future__ import annotations

import uuid

from finforge_core.enums import RuleSeverity
from finforge_core.models.actions import ProposedAction
from finforge_core.models.state import TradingStateSnapshot

from finforge_rules.engine import RuleCheckResult


class OvertradingWarn:
    """Predicate for R-012 (stub)."""

    rule_id = "R-012"
    rule_name = "overtrading_warn"

    def __call__(self, state: TradingStateSnapshot, action: ProposedAction) -> RuleCheckResult:
        return RuleCheckResult(
            rule_check_id=str(uuid.uuid4()),
            rule_id=self.rule_id,
            rule_name=self.rule_name,
            severity=RuleSeverity.WARN,
            passed=True,
            rationale=(
                "R-012 stub: overtrading check requires 30-day trade history "
                "not yet available in state. Auto-pass."
            ),
        )
