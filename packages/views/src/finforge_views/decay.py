"""Render the structure retirement queue - features whose evidence says they lose.

The Phase-3 decay view: structures with enough resolved outcomes whose favorable
rate is below the coin-flip null. The generator reads this to stop proposing
losers; the queue is rebuilt every reconcile, so a structure that recovers drops off.
"""

from __future__ import annotations

from finforge_store.db import EvidenceStore
from finforge_store.queries.hypotheses import all_decay_flags


def render_decay(store: EvidenceStore) -> str:
    rows = all_decay_flags(store)
    lines: list[str] = []
    lines.append("# Structure retirement queue — flagged for decay / negative edge")
    lines.append("")
    lines.append("> Structures with enough resolved outcomes whose favorable rate is below the")
    lines.append("> p=0.5 null: the evidence says they do not pay. The generator deprioritizes")
    lines.append("> these. Rebuilt each reconcile (recovery un-flags). Generated; do not edit.")
    lines.append("")
    if not rows:
        lines.append("_Nothing flagged — no structure is a proven loser yet._")
        return "\n".join(lines)
    lines.append("| Feature | Reason | Win rate | Resolved | Flagged at |")
    lines.append("|---|---|---|---|---|")
    for r in rows:
        feature = str(r["feature"]).replace("|", "\\|")
        lines.append(
            f"| {feature} | {r['reason']} | {float(r['hit_rate']):.0%} "
            f"| {int(r['n_resolved'])} | {r['flagged_at']} |"
        )
    lines.append("")
    return "\n".join(lines)
