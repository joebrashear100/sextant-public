"""Render the verified-edge shelf - the 4-year machine's payoff (Phase 7).

"Come back in N years and find a strategy with a verified edge" is this page: the
structure features whose edge survived multiple-testing correction (ADR-0025), ranked
by learned posterior, plus any real-money promotions on record. A shelf entry is the
strongest claim the machine makes - FDR-confirmed, not merely learned.
"""

from __future__ import annotations

from finforge_store.db import EvidenceStore
from finforge_store.queries.hypotheses import all_confirmations, feature_edge_weights
from finforge_store.queries.promotions import all_promotions


def render_shelf(store: EvidenceStore) -> str:
    confirmations = [c for c in all_confirmations(store) if int(c["is_confirmed"])]
    weights = feature_edge_weights(store)
    promotions = all_promotions(store)

    lines: list[str] = []
    lines.append("# The shelf — verified-edge structures (the payoff)")
    lines.append("")
    lines.append(
        "> FDR-confirmed structure edges (survived multiple-testing correction), ranked by"
    )
    lines.append("> learned posterior. This is the machine's strongest claim; a real-money")
    lines.append("> promotion still requires four independent human-gated locks. Generated.")
    lines.append("")
    if not confirmations:
        lines.append(
            "_No verified edge yet — keep the machine running; confirmation needs sample._"
        )
    else:
        ranked = sorted(
            confirmations, key=lambda c: weights.get(str(c["feature"]), 0.0), reverse=True
        )
        lines.append("| Rank | Feature | Posterior edge | Resolved | Favorable | p-value |")
        lines.append("|---|---|---|---|---|---|")
        for i, c in enumerate(ranked, start=1):
            feature = str(c["feature"]).replace("|", "\\|")
            posterior = weights.get(str(c["feature"]))
            posterior_s = f"{posterior:.3f}" if posterior is not None else "-"
            lines.append(
                f"| {i} | {feature} | {posterior_s} | {int(c['n_resolved'])} "
                f"| {int(c['n_favorable'])} | {float(c['p_value']):.4f} |"
            )
    lines.append("")
    lines.append("## Real-money promotions")
    lines.append("")
    if not promotions:
        lines.append("_None. Promote a confirmed structure with `finforge promote --live <id>`._")
    else:
        lines.append("| Hypothesis | Tier | Armed by | Armed at |")
        lines.append("|---|---|---|---|")
        for p in promotions:
            lines.append(
                f"| `{p['hypothesis_id']}` | {p['tier']} | {p['armed_by']} | {p['armed_at']} |"
            )
    lines.append("")
    return "\n".join(lines)
