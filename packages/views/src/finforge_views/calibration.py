"""Render the calibration report — the morning "is the framework finding an edge?" page."""

from __future__ import annotations

from finforge_backtest.calibration import CalibrationReport


def _bar(win_rate: float, width: int = 10) -> str:
    filled = round(win_rate * width)
    return "#" * filled + "." * (width - filled)


def render_calibration(report: CalibrationReport) -> str:
    lines: list[str] = []
    lines.append("# Calibration — predicted vs realized")
    lines.append("")
    lines.append("> Computed from graded `order_outcomes`. Generated; do not hand-edit.")
    lines.append("")
    lines.append(f"- closed outcomes: **{report.sample_size}**")
    lines.append(f"- resolved (favorable/unfavorable): **{report.resolved_size}**")
    if report.overall_brier_score is not None:
        lines.append(
            f"- Brier score: **{report.overall_brier_score:.3f}** "
            "(lower is better; 0.25 = coin-flip guessing)"
        )
    for note in report.notes:
        lines.append(f"- _{note}_")
    if report.edge is not None:
        e = report.edge
        lines.append("")
        lines.append("## Edge")
        lines.append("")
        lines.append(f"- trades with realized P&L: **{e.n}**")
        if e.avg_predicted_ev_pct is not None:
            lines.append(f"- avg predicted EV/trade: **{e.avg_predicted_ev_pct:+.2f}%**")
        if e.avg_realized_pnl_pct is not None:
            lines.append(f"- avg realized P&L/trade: **{e.avg_realized_pnl_pct:+.2f}%**")
        if e.edge_delta_pct is not None:
            lines.append(
                f"- delta (realized - predicted): **{e.edge_delta_pct:+.2f}%** "
                "(~0 means the rubric keeps its promises)"
            )
    if report.per_criterion:
        lines.append("")
        lines.append("## Per-criterion hit-rate")
        lines.append("")
        lines.append("| # | Criterion | Resolved | Favorable | Hit rate |")
        lines.append("|---|---|---|---|---|")
        for cid, c in report.per_criterion.items():
            name = c.name.replace("|", "\\|")
            lines.append(
                f"| {cid} | {name} | {c.resolved} | {c.favorable} | {c.hit_rate:.0%} |"
            )
    if report.calibration_curve:
        lines.append("")
        lines.append("## Calibration curve (predicted P decile → realized win rate)")
        lines.append("")
        lines.append("```")
        for p in report.calibration_curve:
            lines.append(
                f"{p.bucket_low:.1f}-{p.bucket_high:.1f}  pred {p.predicted_mean:.2f}  "
                f"real {p.realized_win_rate:.2f}  n={p.n:<3d} |{_bar(p.realized_win_rate)}|"
            )
        lines.append("```")
    lines.append("")
    return "\n".join(lines)
