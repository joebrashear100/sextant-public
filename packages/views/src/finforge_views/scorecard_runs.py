"""Render recent scorecard runs (legacy mean + v2.0 asymmetric)."""

from __future__ import annotations

from finforge_store.db import EvidenceStore


def render_recent_asymmetric_scorecards(store: EvidenceStore, limit: int = 20) -> str:
    """Render recent v2.0 Asymmetric Trade Scorecard runs — the canonical rubric."""
    rows = store.conn.execute(
        "SELECT * FROM asymmetric_scorecard_runs ORDER BY run_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    lines: list[str] = ["# Recent v2.0 Asymmetric Scorecard runs", ""]
    if not rows:
        lines.append("_No asymmetric scorecard runs yet._")
        return "\n".join(lines)
    lines.append("| Ticker | Points | Band | Deployable | Filters | DQ | Run at |")
    lines.append("|---|---|---|---|---|---|---|")
    for r in rows:
        deployable = "yes" if r["deployable"] else "no"
        filters = "pass" if r["filters_passed"] else "FAIL"
        dq = "yes" if r["disqualified"] else "no"
        lines.append(
            f"| {r['ticker']} | {r['total_points']}/12 | {r['deploy_band']} "
            f"| {deployable} | {filters} | {dq} | {r['run_at']} |"
        )
    lines.append("")
    return "\n".join(lines)


def render_recent_scorecards(store: EvidenceStore, limit: int = 20) -> str:
    rows = store.conn.execute(
        "SELECT * FROM scorecard_runs ORDER BY run_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    lines: list[str] = []
    lines.append("# Recent scorecard runs")
    lines.append("")
    if not rows:
        lines.append("_No scorecard runs yet._")
        return "\n".join(lines)
    lines.append("| Ticker | Aggregate | Method | Run at | scorecard_run_id |")
    lines.append("|---|---|---|---|---|")
    for r in rows:
        lines.append(
            f"| {r['ticker']} | {r['aggregate_score']:.3f} "
            f"| `{r['aggregate_method']}` | {r['run_at']} "
            f"| `{r['scorecard_run_id'][:12]}…` |"
        )
    lines.append("")
    return "\n".join(lines)
