"""Concrete rule predicates.

Each rule from `docs/migrated/rules.md` is one file in this package. Each
predicate is a callable class with `__call__(state, action) -> RuleCheckResult`.
"""

from finforge_rules.predicates.catalyst_window_block import CatalystWindowBlock
from finforge_rules.predicates.concentration_cap import ConcentrationCap
from finforge_rules.predicates.cooling_off import CoolingOff
from finforge_rules.predicates.invalidation_required import InvalidationRequired
from finforge_rules.predicates.never_sell_voo import NeverSellVoo
from finforge_rules.predicates.overtrading_warn import OvertradingWarn

__all__ = [
    "CatalystWindowBlock",
    "ConcentrationCap",
    "CoolingOff",
    "InvalidationRequired",
    "NeverSellVoo",
    "OvertradingWarn",
]
