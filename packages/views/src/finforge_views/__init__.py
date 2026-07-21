"""finforge view generators — generate human-readable markdown from the store."""

from finforge_views.catalysts import render_catalysts
from finforge_views.positions import render_positions
from finforge_views.scorecard_runs import render_recent_scorecards
from finforge_views.trace import render_trace
from finforge_views.trade_log import render_trade_log

__all__ = [
    "render_catalysts",
    "render_positions",
    "render_recent_scorecards",
    "render_trace",
    "render_trade_log",
]
