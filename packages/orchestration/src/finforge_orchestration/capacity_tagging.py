"""Capacity tagging — observational rolling-ADV computation (ADR-0033).

Bridges the store's point-in-time-fair Quote history to the pure
``finforge_portfolio.capacity`` computation. ``facts_as_of`` orders
chronologically ASCENDING with a LIMIT — calling it with a small limit would
silently return a ticker's OLDEST quotes, not a trailing window, so this
fetches the full point-in-time-fair history up to ``as_of`` and takes the
trailing ``window_days`` slice here, in Python, rather than trying to push a
"last N before cutoff" filter into ``facts_as_of`` itself.

**Observational only** (ADR-0033): nothing here gates discovery, scoring, or
placement. It exists so ``Hypothesis.min_adv_usd``
(``hypothesis_runtime.py``'s documented, deliberate placeholder) has real,
point-in-time-fair data available whenever a future decision is made to wire
capacity into placement — that wiring is explicitly not done here.
"""

from __future__ import annotations

from datetime import datetime

from finforge_core.logging import get_logger
from finforge_core.models.facts import Quote
from finforge_portfolio.capacity import CapacityTag, compute_rolling_adv
from finforge_store.db import EvidenceStore
from finforge_store.queries.temporal import facts_as_of, universe_as_of

logger = get_logger("orchestration.capacity_tagging")

DEFAULT_WINDOW_DAYS = 30


def tag_universe_capacity(
    store: EvidenceStore, *, as_of: datetime, window_days: int = DEFAULT_WINDOW_DAYS
) -> list[CapacityTag]:
    """Rolling ADV for every ticker in the survivorship-safe universe as of ``as_of``."""
    tags: list[CapacityTag] = []
    for ticker in universe_as_of(store, as_of):
        facts = facts_as_of(store, ticker, as_of, kind="quote")
        quotes = [f for f in facts if isinstance(f, Quote)][-window_days:]
        tags.append(compute_rolling_adv(ticker, quotes, window_days=window_days))
    logger.info("capacity_tagged", n_tickers=len(tags), as_of=as_of.isoformat())
    return tags
