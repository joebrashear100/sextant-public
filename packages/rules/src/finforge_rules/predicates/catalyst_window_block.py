"""R-009 — no new entry T-7 days from binary catalyst.

Blocks a buy if any binary `Catalyst` fact for this ticker has an
`expected_date` within 7 days of `state.as_of`.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta

from finforge_core.enums import RuleSeverity, Side
from finforge_core.models.actions import ProposedAction
from finforge_core.models.facts import Catalyst
from finforge_core.models.state import TradingStateSnapshot

from finforge_rules.engine import RuleCheckResult

WINDOW_DAYS = 7


class CatalystWindowBlock:
    """Predicate for R-009."""

    rule_id = "R-009"
    rule_name = "catalyst_window_block"

    def __init__(self, window_days: int = WINDOW_DAYS) -> None:
        if window_days < 0:
            raise ValueError("window_days must be >= 0")
        self._window_days = window_days

    def __call__(self, state: TradingStateSnapshot, action: ProposedAction) -> RuleCheckResult:
        if action.side != Side.BUY:
            return RuleCheckResult(
                rule_check_id=str(uuid.uuid4()),
                rule_id=self.rule_id,
                rule_name=self.rule_name,
                severity=RuleSeverity.BLOCK,
                passed=True,
                rationale="Non-buy action; R-009 not applicable.",
            )
        as_of_date: date = state.as_of.date()
        horizon = as_of_date + timedelta(days=self._window_days)
        offending: list[Catalyst] = []
        for fact in state.facts:
            if not isinstance(fact, Catalyst):
                continue
            if fact.ticker.upper() != action.ticker.upper():
                continue
            if not fact.binary:
                continue
            if fact.expected_date is None:
                continue
            if as_of_date <= fact.expected_date <= horizon:
                offending.append(fact)
        if not offending:
            return RuleCheckResult(
                rule_check_id=str(uuid.uuid4()),
                rule_id=self.rule_id,
                rule_name=self.rule_name,
                severity=RuleSeverity.BLOCK,
                passed=True,
                rationale=(
                    f"No binary catalyst within {self._window_days}d of {as_of_date.isoformat()}."
                ),
            )
        details = ", ".join(
            f"{c.catalyst_type.value}@{c.expected_date.isoformat() if c.expected_date else 'TBD'}"
            for c in offending
        )
        return RuleCheckResult(
            rule_check_id=str(uuid.uuid4()),
            rule_id=self.rule_id,
            rule_name=self.rule_name,
            severity=RuleSeverity.BLOCK,
            passed=False,
            rationale=(
                f"R-009 block: binary catalyst within {self._window_days}d window: {details}."
            ),
        )
