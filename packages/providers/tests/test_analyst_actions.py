"""Analyst-action provider: fixture mapping, normalization, idempotence, fail-soft."""

from __future__ import annotations

from decimal import Decimal

from finforge_core.models.facts import AnalystAction
from finforge_providers.analyst_actions import AnalystActionsProvider


def test_maps_actions_and_drops_unmappable() -> None:
    facts = AnalystActionsProvider().fetch("AAPL")
    assert all(isinstance(f, AnalystAction) for f in facts)
    # Two valid actions; the third (bad action verb) is dropped.
    assert len(facts) == 2
    down = facts[0]
    assert down.action == "downgrade"
    assert down.firm == "Morgan Example"
    assert down.new_price_target == Decimal("195")
    assert down.old_rating == "Buy"


def test_observed_at_is_action_day_stable() -> None:
    a = AnalystActionsProvider().fetch("AAPL")
    b = AnalystActionsProvider().fetch("AAPL")
    assert [f.content_hash for f in a] == [f.content_hash for f in b]
    assert a[0].observed_at.hour == 0  # truncated to the action day


def test_unknown_ticker_is_fail_soft() -> None:
    assert AnalystActionsProvider().fetch("NOPE") == []
