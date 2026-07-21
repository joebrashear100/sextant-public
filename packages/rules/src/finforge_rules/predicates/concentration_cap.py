"""R-002 — concentration cap. Warn if `target_size_pct` exceeds threshold.

Threshold defaults to 0.05 (5%); configurable via constructor.
"""

from __future__ import annotations

import uuid

from finforge_core.enums import RuleSeverity
from finforge_core.models.actions import ProposedAction
from finforge_core.models.state import TradingStateSnapshot

from finforge_rules.engine import RuleCheckResult

DEFAULT_CAP_PCT = 0.05


class ConcentrationCap:
    """Predicate for R-002."""

    rule_id = "R-002"
    rule_name = "concentration_cap"

    def __init__(self, cap_pct: float = DEFAULT_CAP_PCT) -> None:
        if cap_pct <= 0.0 or cap_pct > 1.0:
            raise ValueError("cap_pct must be in (0.0, 1.0]")
        self._cap_pct = cap_pct

    def __call__(self, state: TradingStateSnapshot, action: ProposedAction) -> RuleCheckResult:
        size = action.target_size_pct
        if size is None or size <= self._cap_pct:
            return RuleCheckResult(
                rule_check_id=str(uuid.uuid4()),
                rule_id=self.rule_id,
                rule_name=self.rule_name,
                severity=RuleSeverity.WARN,
                passed=True,
                rationale=(f"target_size_pct={size} <= cap {self._cap_pct}; ok."),
            )
        return RuleCheckResult(
            rule_check_id=str(uuid.uuid4()),
            rule_id=self.rule_id,
            rule_name=self.rule_name,
            severity=RuleSeverity.WARN,
            passed=False,
            rationale=(
                f"R-002 warn: target_size_pct={size} exceeds cap "
                f"{self._cap_pct}. Override allowed with rationale."
            ),
        )
