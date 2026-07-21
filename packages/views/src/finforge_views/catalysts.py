"""Render upcoming catalysts as a watchlist view."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from finforge_store.db import EvidenceStore


def render_catalysts(store: EvidenceStore, *, days_ahead: int = 90) -> str:
    """Lists Catalyst facts whose expected_date is within the next ``days_ahead``."""
    rows = store.conn.execute(
        "SELECT * FROM facts WHERE kind = 'catalyst' ORDER BY observed_at DESC LIMIT 500"
    ).fetchall()
    today = datetime.now(tz=UTC).date()
    upcoming: list[dict[str, object]] = []
    for r in rows:
        payload = json.loads(r["payload_json"])
        expected = payload.get("expected_date") or payload.get("confirmed_date")
        if not expected:
            continue
        try:
            event_date = datetime.fromisoformat(expected).date()
        except ValueError:
            continue
        delta = (event_date - today).days
        if 0 <= delta <= days_ahead:
            upcoming.append(
                {
                    "ticker": r["ticker"],
                    "type": payload.get("catalyst_type", "?"),
                    "date": expected,
                    "binary": payload.get("binary", False),
                    "notes": payload.get("notes", ""),
                    "T_minus": delta,
                }
            )
    upcoming.sort(key=lambda c: c["T_minus"])  # type: ignore[arg-type,return-value]
    lines: list[str] = []
    lines.append(f"# Catalysts (next {days_ahead} days)")
    lines.append("")
    lines.append("> Generated from `data/evidence.db`. Do not hand-edit.")
    lines.append("")
    if not upcoming:
        lines.append("_No upcoming catalysts in window._")
        return "\n".join(lines)
    lines.append("| Ticker | Type | Date | T-? | Binary | Notes |")
    lines.append("|---|---|---|---|---|---|")
    for c in upcoming:
        binary = "Y" if c["binary"] else ""
        lines.append(
            f"| {c['ticker']} | {c['type']} | {c['date']} "
            f"| T-{c['T_minus']} | {binary} | {c['notes']} |"
        )
    lines.append("")
    return "\n".join(lines)
