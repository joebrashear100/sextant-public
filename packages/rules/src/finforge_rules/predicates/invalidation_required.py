"""R-006 — buys require a written invalidation criterion.

Blocks a buy if the proposed action's rationale does not mention
"invalidation" *and* `state.metadata["invalidation"]` is missing or empty.
"""

from __future__ import annotations

import uuid

from finforge_core.enums import RuleSeverity, Side
from finforge_core.models.actions import ProposedAction
from finforge_core.models.state import TradingStateSnapshot

from finforge_rules.engine import RuleCheckResult


class InvalidationRequired:
    """Predicate for R-006."""

    rule_id = "R-006"
    rule_name = "invalidation_required"

    def __call__(self, state: TradingStateSnapshot, action: ProposedAction) -> RuleCheckResult:
        is_buy = action.side in (Side.BUY, Side.SHORT)
        if not is_buy:
            return RuleCheckResult(
                rule_check_id=str(uuid.uuid4()),
                rule_id=self.rule_id,
                rule_name=self.rule_name,
                severity=RuleSeverity.BLOCK,
                passed=True,
                rationale="Non-buy action; R-006 not applicable.",
            )
        rationale_text = (action.rationale or "").lower()
        meta_invalidation_raw = state.metadata.get("invalidation", "")
        meta_invalidation = (
            str(meta_invalidation_raw).strip() if meta_invalidation_raw is not None else ""
        )
        has_keyword = "invalidation" in rationale_text
        has_meta = bool(meta_invalidation)
        passed = has_keyword or has_meta
        if passed:
            return RuleCheckResult(
                rule_check_id=str(uuid.uuid4()),
                rule_id=self.rule_id,
                rule_name=self.rule_name,
                severity=RuleSeverity.BLOCK,
                passed=True,
                rationale="Invalidation present (rationale or state.metadata).",
            )
        return RuleCheckResult(
            rule_check_id=str(uuid.uuid4()),
            rule_id=self.rule_id,
            rule_name=self.rule_name,
            severity=RuleSeverity.BLOCK,
            passed=False,
            rationale=(
                "R-006 block: buy action lacks 'invalidation' in rationale "
                "and state.metadata['invalidation'] is empty."
            ),
        )
