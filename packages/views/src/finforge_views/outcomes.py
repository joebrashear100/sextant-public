"""Render graded order outcomes: prediction vs realized, one row per placed order."""

from __future__ import annotations

from finforge_store.db import EvidenceStore
from finforge_store.queries.outcomes import all_outcomes


def _fmt(value: object, spec: str = "") -> str:
    if value is None:
        return "—"
    if spec:
        return format(float(str(value)), spec)
    return str(value).replace("|", "\\|")


def render_outcomes(store: EvidenceStore) -> str:
    rows = all_outcomes(store)
    lines: list[str] = []
    lines.append("# Order outcomes")
    lines.append("")
    lines.append("> Prediction captured at trade time; realized side filled by")
    lines.append("> `finforge reconcile`. Generated from `data/evidence.db`. Do not hand-edit.")
    lines.append("")
    if not rows:
        lines.append("_No graded orders yet — place a live-paper trade, then reconcile._")
        return "\n".join(lines)
    lines.append(
        "| Order | Ticker | Status | Pred P | Pred EV% | Points | Fill | Exit "
        "| P&L % | Resolution |"
    )
    lines.append("|---|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        lines.append(
            f"| {_fmt(r['order_id'])} | {_fmt(r['ticker'])} | {_fmt(r['outcome_status'])} "
            f"| {_fmt(r['predicted_p'], '.2f')} | {_fmt(r['predicted_ev_pct'], '.1f')} "
            f"| {_fmt(r['total_points'])} | {_fmt(r['fill_price'])} | {_fmt(r['exit_price'])} "
            f"| {_fmt(r['realized_pnl_pct'], '+.2f')} | {_fmt(r['catalyst_resolution'])} |"
        )
    lines.append("")
    return "\n".join(lines)
