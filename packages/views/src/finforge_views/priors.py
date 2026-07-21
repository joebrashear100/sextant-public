"""Render the self-tuned priors — what the framework has learned per catalyst type.

The "instincts" view: one row per catalyst type that has cleared the min-sample
gate, showing how many resolved outcomes fed the estimate, the raw favorable
rate, and the Bayesian-shrunk posterior that scoring actually uses as its base P.
"""

from __future__ import annotations

from finforge_store.db import EvidenceStore
from finforge_store.queries.learned_priors import all_learned_priors


def render_priors(store: EvidenceStore) -> str:
    rows = all_learned_priors(store)
    lines: list[str] = []
    lines.append("# Learned priors — self-tuned P(favorable) per catalyst type")
    lines.append("")
    lines.append("> Bayesian-shrunk from graded `order_outcomes` on every `finforge reconcile`.")
    lines.append("> A row appears only once a type has enough resolved outcomes; scoring uses")
    lines.append("> `posterior_p` as its base probability. Generated; do not hand-edit.")
    lines.append("")
    if not rows:
        lines.append(
            "_No learned priors yet — a catalyst type needs enough resolved outcomes "
            "(favorable/unfavorable) to clear the min-sample gate._"
        )
        return "\n".join(lines)
    lines.append("| Catalyst type | Resolved | Favorable | Win rate | Anchor | Posterior P |")
    lines.append("|---|---|---|---|---|---|")
    for r in rows:
        catalyst_type = str(r["catalyst_type"]).replace("|", "\\|")
        n_resolved = int(r["n_resolved"])
        n_favorable = int(r["n_favorable"])
        win_rate = n_favorable / n_resolved if n_resolved else 0.0
        prior_mean = float(r["prior_mean"])
        posterior_p = float(r["posterior_p"])
        lines.append(
            f"| {catalyst_type} | {n_resolved} | {n_favorable} | {win_rate:.0%} "
            f"| {prior_mean:.2f} | {posterior_p:.3f} |"
        )
    lines.append("")
    return "\n".join(lines)
