"""finforge evidence store: SQLite-backed persistence for facts, scores, recommendations."""

from finforge_store.db import EvidenceStore, get_store
from finforge_store.queries.facts import (
    facts_by_kind,
    find_facts_by_ticker,
    get_fact,
    list_recent_facts,
)
from finforge_store.queries.recommendations import get_recommendation, trace_provenance
from finforge_store.queries.scoring import get_scorecard_run
from finforge_store.queries.temporal import facts_as_of, universe_as_of
from finforge_store.writers.cross_checks import write_cross_check
from finforge_store.writers.facts import write_fact
from finforge_store.writers.recommendations import write_recommendation
from finforge_store.writers.scoring import write_scorecard_run
from finforge_store.writers.securities import close_security_period, register_security

__all__ = [
    "EvidenceStore",
    "close_security_period",
    "facts_as_of",
    "facts_by_kind",
    "find_facts_by_ticker",
    "get_fact",
    "get_recommendation",
    "get_scorecard_run",
    "get_store",
    "list_recent_facts",
    "register_security",
    "trace_provenance",
    "universe_as_of",
    "write_cross_check",
    "write_fact",
    "write_recommendation",
    "write_scorecard_run",
]
