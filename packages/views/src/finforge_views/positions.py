"""Render current recommendations as a positions-style markdown view."""

from __future__ import annotations

from finforge_store.db import EvidenceStore


def render_positions(store: EvidenceStore) -> str:
    """Latest recommendation per ticker, presented as a positions board."""
    rows = store.conn.execute(
        "SELECT r.* FROM recommendations r "
        "JOIN ("
        "  SELECT ticker, MAX(issued_at) AS max_issued FROM recommendations "
        "  GROUP BY ticker"
        ") last ON last.ticker = r.ticker AND last.max_issued = r.issued_at "
        "ORDER BY r.ticker"
    ).fetchall()

    lines: list[str] = []
    lines.append("# Positions")
    lines.append("")
    lines.append("> Generated from `data/evidence.db`. Do not hand-edit.")
    lines.append("")
    if not rows:
        lines.append("_No recommendations issued yet._")
        return "\n".join(lines)

    lines.append("| Ticker | Decision | Conf. | Issued | Rationale |")
    lines.append("|---|---|---|---|---|")
    for row in rows:
        rationale = (row["rationale"] or "").replace("|", "\\|").replace("\n", " ")
        if len(rationale) > 80:
            rationale = rationale[:77] + "…"
        lines.append(
            f"| {row['ticker']} | `{row['decision']}` | {row['confidence']:.2f} "
            f"| {row['issued_at']} | {rationale} |"
        )
    lines.append("")
    return "\n".join(lines)
