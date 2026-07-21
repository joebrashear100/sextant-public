"""Rolling average-dollar-volume — a point-in-time-fair capacity signal (ADR-0033).

Distinct from the per-hypothesis ``Hypothesis.min_adv_usd`` gate — still a
deliberate, documented placeholder never enforced at placement
(``hypothesis_runtime.py``) — and from the existing snapshot-style
dollar-volume figures elsewhere (``discovery_v2.py``'s latest-quote
approximation, ``criterion_09_liquidity.py``'s scorer gate, the
``fundamentals`` provider's pass-through "hard evidence" ADV from an external
source). This is a genuine ROLLING average computed entirely from the store's
own ``Quote`` history.

Kept PURE like every other module in this package (no ``finforge_store``
import here, anywhere in ``finforge_portfolio``): the caller is responsible
for point-in-time-fair filtering (``facts_as_of`` at the as-of cutoff) and
windowing (the trailing N quotes before that cutoff) before calling this —
see ``finforge_orchestration.capacity_tagging`` for that wiring.

**Observational only.** Nothing in this module or its caller gates discovery,
scoring, or placement — it exists so a real, point-in-time-fair capacity
signal is available whenever a future decision is made to wire it into
``Hypothesis.min_adv_usd`` enforcement. That wiring is explicitly not done
here.
"""

from __future__ import annotations

from collections.abc import Sequence

from finforge_core.models.facts import Quote
from pydantic import BaseModel, ConfigDict


class CapacityTag(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    ticker: str
    rolling_adv_usd: float | None
    n_observations: int
    window_days: int


def compute_rolling_adv(ticker: str, quotes: Sequence[Quote], *, window_days: int) -> CapacityTag:
    """Average dollar volume (price * volume) over the supplied Quote window.

    ``None`` when no quote in the window carries a volume figure — an honest
    "unknown", never a fabricated zero (a $0 ADV would misleadingly read as
    "provably illiquid" rather than "no data").
    """
    dollar_volumes = [float(q.price) * q.volume for q in quotes if q.volume is not None]
    if not dollar_volumes:
        return CapacityTag(
            ticker=ticker, rolling_adv_usd=None, n_observations=0, window_days=window_days
        )
    return CapacityTag(
        ticker=ticker,
        rolling_adv_usd=sum(dollar_volumes) / len(dollar_volumes),
        n_observations=len(dollar_volumes),
        window_days=window_days,
    )
