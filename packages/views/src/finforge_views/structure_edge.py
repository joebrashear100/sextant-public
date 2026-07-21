"""Render learned structure edge — which STRUCTURES the machine found pay.

The Level-3 view: one row per structure feature that cleared the min-sample gate,
showing how many graded outcomes carried it, the raw favorable rate, and the
Bayesian-shrunk posterior the generator uses to bias what it proposes next. This
is the answer to "do floor-gated + insider-confirmed structures beat bare catalyst
bets?" once enough outcomes exist.
"""

from __future__ import annotations

from finforge_store.db import EvidenceStore
from finforge_store.queries.hypotheses import all_structure_edges


def render_structure_edge(store: EvidenceStore) -> str:
    rows = all_structure_edges(store)
    lines: list[str] = []
    lines.append("# Structure edge — self-tuned P(favorable) per strategy feature")
    lines.append("")
    lines.append("> Bayesian-shrunk from graded `order_outcomes`, credited to every structure")
    lines.append("> feature of the hypothesis that produced each trade. Higher posterior = the")
    lines.append("> structure has paid; the generator samples toward it. Generated; do not edit.")
    lines.append("")
    if not rows:
        lines.append(
            "_No structure edge learned yet — features need enough resolved outcomes "
            "(favorable/unfavorable) to clear the min-sample gate._"
        )
        return "\n".join(lines)
    lines.append("| Feature | Resolved | Favorable | Win rate | Posterior edge |")
    lines.append("|---|---|---|---|---|")
    for r in rows:
        feature = str(r["feature"]).replace("|", "\\|")
        n_resolved = int(r["n_resolved"])
        n_favorable = int(r["n_favorable"])
        win_rate = n_favorable / n_resolved if n_resolved else 0.0
        posterior_p = float(r["posterior_p"])
        lines.append(
            f"| {feature} | {n_resolved} | {n_favorable} | {win_rate:.0%} | {posterior_p:.3f} |"
        )
    lines.append("")
    return "\n".join(lines)
