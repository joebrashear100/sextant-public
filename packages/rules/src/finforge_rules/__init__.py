"""finforge rules engine.

Each rule from `docs/migrated/rules.md` is a typed predicate. The engine
collects predicates, evaluates them against `(state, proposed_action)`, and
returns a list of `RuleCheck` records suitable for persistence in the store.

Predicates return a `RuleCheckResult` (defined here) which the engine adapts
to the persisted `finforge_core.models.actions.RuleCheck`.
"""

from finforge_rules.engine import (
    Predicate,
    RuleCheckResult,
    RuleEngine,
    default_engine,
    to_rule_check,
)

__all__ = [
    "Predicate",
    "RuleCheckResult",
    "RuleEngine",
    "default_engine",
    "to_rule_check",
]
