"""Render the trades table as a chronological log."""

from __future__ import annotations

from finforge_store.db import EvidenceStore


def render_trade_log(store: EvidenceStore, *, limit: int = 200) -> str:
    rows = store.conn.execute(
        "SELECT * FROM trades ORDER BY executed_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    lines: list[str] = []
    lines.append("# Trade log")
    lines.append("")
    lines.append("> Generated from `data/evidence.db`. Do not hand-edit.")
    lines.append("")
    if not rows:
        lines.append("_No trades recorded yet._")
        return "\n".join(lines)
    lines.append("| Date | Ticker | Side | Shares | Price | Thesis | Invalidation |")
    lines.append("|---|---|---|---|---|---|---|")
    for r in rows:
        thesis = (r["thesis"] or "").replace("|", "\\|")
        invalidation = (r["invalidation"] or "").replace("|", "\\|")
        lines.append(
            f"| {r['executed_at']} | {r['ticker']} | {r['side']} "
            f"| {r['shares']} | {r['price']} | {thesis} | {invalidation} |"
        )
    lines.append("")
    return "\n".join(lines)
