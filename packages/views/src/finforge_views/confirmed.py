"""Render FDR-confirmed structure edges - the verified-edge shortlist.

The Phase-3 view: which structure features have an edge that survived a
Benjamini-Hochberg false-discovery-rate correction across everything tested, so a
"confirmed" here is unlikely to be multiple-testing luck. A learned posterior alone
(see `view structure-edge`) is not enough to appear as confirmed.
"""

from __future__ import annotations

from finforge_store.db import EvidenceStore
from finforge_store.queries.hypotheses import all_confirmations


def render_confirmed(store: EvidenceStore) -> str:
    rows = all_confirmations(store)
    lines: list[str] = []
    lines.append("# Confirmed structure edges — survived multiple-testing correction")
    lines.append("")
    lines.append("> One row per structure feature TESTED for a real edge. `confirmed` means the")
    lines.append("> favorable rate beat the p=0.5 no-edge null AND cleared a Benjamini-Hochberg")
    lines.append("> FDR correction across all features tested. Generated; do not hand-edit.")
    lines.append("")
    if not rows:
        lines.append(
            "_Nothing tested yet — features need resolved outcomes past the min-sample gate._"
        )
        return "\n".join(lines)
    lines.append("| Feature | Resolved | Favorable | Win rate | p-value | BH alpha | Verdict |")
    lines.append("|---|---|---|---|---|---|---|")
    for r in rows:
        feature = str(r["feature"]).replace("|", "\\|")
        n = int(r["n_resolved"])
        k = int(r["n_favorable"])
        win = k / n if n else 0.0
        verdict = "CONFIRMED" if int(r["is_confirmed"]) else "-"
        lines.append(
            f"| {feature} | {n} | {k} | {win:.0%} | {float(r['p_value']):.4f} "
            f"| {float(r['corrected_alpha']):.4f} | {verdict} |"
        )
    lines.append("")
    return "\n".join(lines)
