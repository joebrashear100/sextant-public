"""Render the hypothesis population — what the generator has invented.

One row per persisted structural spec: its origin (seed/llm/mutation), the edge it
claims, the route it compiled to, and its structure features. The operator's
window into what the machine is currently probing the market with.
"""

from __future__ import annotations

import json

from finforge_store.db import EvidenceStore
from finforge_store.queries.hypotheses import all_hypotheses


def render_hypotheses(store: EvidenceStore) -> str:
    rows = all_hypotheses(store)
    lines: list[str] = []
    lines.append("# Hypotheses — the meta generator's strategy population")
    lines.append("")
    lines.append("> Structures the generator has proposed and compiled. Once a hypothesis's")
    lines.append("> trades grade out, its features feed `finforge view structure-edge`.")
    lines.append("> Generated; do not hand-edit.")
    lines.append("")
    if not rows:
        lines.append("_No hypotheses yet — run `finforge hypothesize`._")
        return "\n".join(lines)
    lines.append("| ID | Name | Origin | Gen | Edge | Route | Features |")
    lines.append("|---|---|---|---|---|---|---|")
    for r in rows:
        try:
            features = ", ".join(json.loads(r["structure_features"]))
        except (TypeError, json.JSONDecodeError):
            features = ""
        name = str(r["name"]).replace("|", "\\|")
        edge = str(r["edge_source"]).replace("|", "\\|")
        route = str(r["route"] or "").replace("|", "\\|")
        features = features.replace("|", "\\|")
        lines.append(
            f"| `{r['hypothesis_id']}` | {name} | {r['origin']} | {r['generation']} "
            f"| {edge} | {route} | {features} |"
        )
    lines.append("")
    return "\n".join(lines)
