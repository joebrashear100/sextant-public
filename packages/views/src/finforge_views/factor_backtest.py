"""Render the factor-sleeve walk-forward backtest report (ADR-0036).

Distinct from ``factor_exposure.py``'s ``render_factor_tilt`` — that is a
single point-in-time snapshot; this is the long-horizon Sharpe/t-stat
verification computed by
``finforge_orchestration.factor_backtest.run_factor_backtest`` over many
historical rebalance dates.
"""

from __future__ import annotations

from finforge_orchestration.factor_backtest import FactorBacktestReport
from finforge_portfolio.return_stats import ReturnStats


def _stats_lines(stats: ReturnStats | None) -> list[str]:
    if stats is None:
        return ["_withheld — insufficient sample._"]
    lines = [f"- periods: **{stats.n_periods}**"]
    lines.append(f"- annualized return: **{stats.annualized_return_pct:+.2%}**")
    if stats.annualized_vol_pct is not None:
        lines.append(f"- annualized volatility: **{stats.annualized_vol_pct:.2%}**")
    if stats.sharpe_ratio is not None:
        lines.append(f"- Sharpe ratio: **{stats.sharpe_ratio:+.2f}**")
    if stats.t_stat is not None:
        lines.append(f"- t-stat: **{stats.t_stat:+.2f}** (raw statistic, not a p-value)")
    return lines


def render_factor_backtest(report: FactorBacktestReport) -> str:
    lines: list[str] = []
    lines.append("# Factor-sleeve backtest — tilt vs. equal-weight benchmark")
    lines.append("")
    lines.append(
        "> Long-horizon Sharpe/t-stat verification (ADR-0036), not per-trade FDR "
        "confirmation. Generated; do not hand-edit."
    )
    lines.append(
        f"> {len(report.periods)} period(s) walked; each stat below needs "
        f"{report.min_periods_required}+ of its own periods to report."
    )
    lines.append("")
    for note in report.notes:
        lines.append(f"- _{note}_")
    if report.notes:
        lines.append("")
    lines.append("## Tilt")
    lines.append("")
    lines.extend(_stats_lines(report.tilt_stats))
    lines.append("")
    lines.append("## Benchmark (equal-weight universe)")
    lines.append("")
    lines.extend(_stats_lines(report.benchmark_stats))
    lines.append("")
    lines.append("## Excess (tilt minus benchmark, paired periods)")
    lines.append("")
    lines.extend(_stats_lines(report.excess_stats))
    lines.append("")
    return "\n".join(lines)
