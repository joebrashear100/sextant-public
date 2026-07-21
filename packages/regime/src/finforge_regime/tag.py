"""Regime tag computed from latest macro facts in the store.

POC scope: returns a RegimeTag derived from FundamentalMetric facts whose
metric_name starts "fred:" (VIX, yield-curve, etc.). Real impl (Phase 3 P3-E)
scores each component into a typed regime label.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Literal

from finforge_store.db import EvidenceStore
from pydantic import BaseModel, ConfigDict


class RegimeTag(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    label: Literal["risk_on", "neutral", "risk_off", "unknown"]
    vix: float | None
    yield_curve_2y10y: float | None
    fomc_in_window: bool
    rationale: str
    as_of: datetime


def current_regime(store: EvidenceStore, *, now: datetime | None = None) -> RegimeTag:
    when = now or datetime.now(tz=UTC)
    vix = _latest_metric(store, "fred:VIXCLS")
    spread = _latest_metric(store, "fred:T10Y2Y")
    label: Literal["risk_on", "neutral", "risk_off", "unknown"]
    rationale_parts: list[str] = []
    if vix is None and spread is None:
        label = "unknown"
        rationale_parts.append("no fred metrics available")
    else:
        score = 0
        if vix is not None:
            if vix < 15:
                score += 1
                rationale_parts.append(f"VIX={vix:.1f} (<15 risk-on)")
            elif vix > 25:
                score -= 1
                rationale_parts.append(f"VIX={vix:.1f} (>25 risk-off)")
            else:
                rationale_parts.append(f"VIX={vix:.1f} (neutral)")
        if spread is not None:
            if spread < 0:
                score -= 1
                rationale_parts.append(f"2y/10y={spread:.2f} (inverted)")
            else:
                rationale_parts.append(f"2y/10y={spread:.2f}")
        label = "risk_on" if score > 0 else ("risk_off" if score < 0 else "neutral")
    return RegimeTag(
        label=label,
        vix=vix,
        yield_curve_2y10y=spread,
        fomc_in_window=False,  # Phase 3 wires the FOMC calendar
        rationale="; ".join(rationale_parts),
        as_of=when,
    )


def _latest_metric(store: EvidenceStore, metric_name: str) -> float | None:
    row = store.conn.execute(
        "SELECT payload_json FROM facts WHERE kind = 'fundamental_metric' "
        "AND ticker = '__macro__' AND payload_json LIKE ? "
        "ORDER BY observed_at DESC LIMIT 1",
        (f'%"metric_name":"{metric_name}"%',),
    ).fetchone()
    if row is None:
        return None
    payload = json.loads(row["payload_json"])
    try:
        return float(payload["metric_value"])
    except (KeyError, ValueError, TypeError):
        return None
