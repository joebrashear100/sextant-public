"""Cross-check helper: compare two facts on a named metric, produce CrossCheck."""

from __future__ import annotations

import uuid
from decimal import Decimal

from finforge_core.models.facts import Fact
from finforge_core.models.scoring import CrossCheck


def _as_float(value: Decimal | float | int) -> float:
    return float(value)


def cross_check(
    primary: Fact,
    secondary: Fact,
    *,
    metric_name: str,
    primary_value: Decimal | float | int,
    secondary_value: Decimal | float | int,
    threshold_pct: float = 0.005,
) -> CrossCheck:
    """Compare two facts on a named metric.

    Caller supplies the values explicitly because Fact subtypes have different
    field names (Quote.price, FundamentalMetric.metric_value, etc.).
    """
    pv = _as_float(primary_value)
    sv = _as_float(secondary_value)
    if pv == 0.0 and sv == 0.0:
        delta_pct = 0.0
    elif pv == 0.0:
        delta_pct = float("inf")
    else:
        delta_pct = abs(sv - pv) / abs(pv)
    return CrossCheck(
        cross_check_id=str(uuid.uuid4()),
        primary_fact_id=primary.content_hash,
        secondary_fact_id=secondary.content_hash,
        metric_name=metric_name,
        primary_value=primary_value,
        secondary_value=secondary_value,
        delta_pct=delta_pct,
        agrees=delta_pct <= threshold_pct,
        threshold_pct=threshold_pct,
    )
