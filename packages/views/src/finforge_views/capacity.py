"""Render the rolling-ADV capacity tags (ADR-0033) — observational, not a gate.

Shows each survivorship-safe universe ticker's trailing average dollar volume,
computed point-in-time-fair as of render time. Nothing here reflects, or
feeds back into, any placement/discovery decision — see
``finforge_orchestration.capacity_tagging`` for why.
"""

from __future__ import annotations

from datetime import datetime

from finforge_orchestration.capacity_tagging import DEFAULT_WINDOW_DAYS, tag_universe_capacity
from finforge_store.db import EvidenceStore


def render_capacity(store: EvidenceStore, as_of: datetime) -> str:
    tags = tag_universe_capacity(store, as_of=as_of)
    lines: list[str] = []
    lines.append(f"# Capacity tags — trailing {DEFAULT_WINDOW_DAYS}-day rolling ADV")
    lines.append("")
    lines.append(f"> As of {as_of.isoformat()}. Observational only (ADR-0033) — this view")
    lines.append("> reports a point-in-time-fair capacity signal; it does not gate discovery,")
    lines.append("> scoring, or placement. Generated; do not hand-edit.")
    lines.append("")
    if not tags:
        lines.append("_No tickers in the survivorship-safe universe as of this timestamp._")
        return "\n".join(lines)
    lines.append("| Ticker | Rolling ADV (USD) | Observations | Window (days) |")
    lines.append("|---|---|---|---|")
    for tag in sorted(tags, key=lambda t: t.ticker):
        adv = f"${tag.rolling_adv_usd:,.0f}" if tag.rolling_adv_usd is not None else "unknown"
        lines.append(f"| {tag.ticker} | {adv} | {tag.n_observations} | {tag.window_days} |")
    lines.append("")
    return "\n".join(lines)
