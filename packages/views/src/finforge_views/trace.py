"""Render a recommendation's provenance chain as readable markdown."""

from __future__ import annotations

from typing import Any

from finforge_store.db import EvidenceStore
from finforge_store.queries.asymmetric import latest_asymmetric_for_ticker
from finforge_store.queries.recommendations import trace_provenance


def render_trace(store: EvidenceStore, recommendation_id: str) -> str:
    chain = trace_provenance(store, recommendation_id)
    if "error" in chain:
        return f"# Trace error\n\n{chain['error']}\n"
    rec = chain["recommendation"]
    sr = chain["scorecard_run"]
    lines: list[str] = []
    lines.append(f"# Provenance: Recommendation `{rec['recommendation_id']}`")
    lines.append("")
    lines.append("## Recommendation")
    lines.append("")
    lines.append(f"- **Ticker:** {rec['ticker']}")
    lines.append(f"- **Decision:** `{rec['decision']}`")
    lines.append(f"- **Confidence:** {rec['confidence']:.2f}")
    lines.append(f"- **Issued:** {rec['issued_at']}")
    if rec.get("cost_usd"):
        lines.append(f"- **Cost (USD):** {rec['cost_usd']}")
    lines.append("")
    lines.append("**Rationale:**")
    lines.append("")
    lines.append(f"> {rec['rationale']}")
    lines.append("")
    lines.append("## Scorecard run")
    lines.append("")
    lines.append(f"- **scorecard_run_id:** `{sr['scorecard_run_id']}`")
    lines.append(f"- **Aggregate score:** {sr['aggregate_score']:.3f}")
    lines.append(f"- **Method:** `{sr['aggregate_method']}`")
    lines.append(f"- **Run at:** {sr['run_at']}")
    lines.append("")
    lines.append("## Criteria")
    lines.append("")
    for c in chain["criteria"]:
        lines.append(f"### {c['criterion_id']}. {c['criterion_name']}")
        lines.append("")
        lines.append(f"- score = **{c['score']:.3f}**, confidence = {c['confidence']:.2f}")
        lines.append(f"- {c['rationale']}")
        if c["evidence"]:
            lines.append("- Evidence:")
            for e in c["evidence"]:
                lines.append(
                    f"    - `{e['fact_id'][:12]}…` · {e['kind']} · {e['source']} "
                    f"· observed {e['observed_at']}"
                )
        lines.append("")
    _append_asymmetric(lines, store, rec["ticker"])
    rule_checks: list[dict[str, Any]] = chain.get("rule_checks", [])
    if rule_checks:
        lines.append("## Rule checks")
        lines.append("")
        for rc in rule_checks:
            mark = "✓" if rc["passed"] else "✗"
            override = " [OVERRIDDEN]" if rc.get("overridden") else ""
            lines.append(
                f"- {mark} **{rc['rule_id']}** · {rc['severity']} · "
                f"{rc['rule_name']}{override}: {rc['rationale']}"
            )
        lines.append("")
    return "\n".join(lines)


def _append_asymmetric(lines: list[str], store: EvidenceStore, ticker: str) -> None:
    """Append the v2.0 asymmetric scorecard section — the canonical decision basis."""
    card = latest_asymmetric_for_ticker(store, ticker)
    if card is None:
        return
    lines.append("## v2.0 Asymmetric Scorecard")
    lines.append("")
    lines.append(f"- **Points:** {card['total_points']}/12 ({card['deploy_band']} band)")
    lines.append(f"- **Deployable:** {'yes' if card['deployable'] else 'no'}")
    lines.append(f"- **Summary:** {card['summary']}")
    lines.append("")
    lines.append("| # | Criterion | Earned | Max |")
    lines.append("|---|---|---|---|")
    for cp in card["criteria"]:
        lines.append(f"| {cp['criterion_id']} | {cp['name']} | {cp['earned']} | {cp['maximum']} |")
    fired = [g for g in card["gates"] if g["triggered"] and g["kind"] == "disqualifier"]
    failed = [g for g in card["gates"] if not g["triggered"] and g["kind"] == "filter"]
    if failed:
        lines.append("")
        lines.append("**Failed filters:** " + ", ".join(g["name"] for g in failed))
    if fired:
        lines.append("")
        lines.append("**Fired disqualifiers:** " + ", ".join(g["name"] for g in fired))
    lines.append("")
