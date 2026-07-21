"""Render the current point-in-time factor tilt (ADR-0036) — observational, not a gate.

Shows each survivorship-safe universe ticker's value/momentum/quality/size
factor scores and composite, computed point-in-time-fair as of render time —
see ``finforge_orchestration.factor_exposure_tagging`` for why. This is a
snapshot, not a performance claim; the separate long-horizon Sharpe/t-stat
verification of the same sleeve over calendar time lives in
``finforge_orchestration.factor_backtest`` / ``render_factor_backtest``.
"""

from __future__ import annotations

from datetime import datetime

from finforge_orchestration.factor_exposure_tagging import tag_universe_factor_exposure
from finforge_store.db import EvidenceStore


def _fmt(value: float | None) -> str:
    return f"{value:+.2f}" if value is not None else "unknown"


def render_factor_tilt(store: EvidenceStore, as_of: datetime) -> str:
    report = tag_universe_factor_exposure(store, as_of=as_of)
    lines: list[str] = []
    lines.append("# Factor tilt — value / momentum / quality / size")
    lines.append("")
    lines.append(f"> As of {as_of.isoformat()}. Observational (ADR-0036) — a cross-sectional")
    lines.append(
        f"> snapshot, not a backtest; composite withheld below "
        f"{report.min_factors_required} of 4 factors present. Generated; do not hand-edit."
    )
    lines.append("")
    if not report.scores:
        lines.append("_No tickers in the survivorship-safe universe as of this timestamp._")
        return "\n".join(lines)
    lines.append("| Ticker | Value | Momentum | Quality | Size | Composite | Factors |")
    lines.append("|---|---|---|---|---|---|---|")
    for s in sorted(report.scores, key=lambda s: s.ticker):
        composite = (
            f"**{_fmt(s.composite_score)}**" if s.composite_score is not None else "withheld"
        )
        lines.append(
            f"| {s.ticker} | {_fmt(s.value_score)} | {_fmt(s.momentum_score)} | "
            f"{_fmt(s.quality_score)} | {_fmt(s.size_score)} | {composite} | "
            f"{s.factors_available}/4 |"
        )
    lines.append("")
    return "\n".join(lines)
