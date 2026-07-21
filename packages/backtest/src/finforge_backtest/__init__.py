"""finforge backtest engine.

Phase 3 closes Gaps #1, #2 (the most important measurement work). The replay
walks the facts table by ``fetched_at`` and re-runs scoring as if it were
the time of each fact. Calibration compares predicted P vs realized P.
"""

from finforge_backtest.calibration import calibration_report
from finforge_backtest.montecarlo import (
    MonteCarloConfig,
    MonteCarloReport,
    TradeSpec,
    passes_go_live_gate,
    simulate_strategy,
)
from finforge_backtest.replay import ReplayResult, replay_scoring

__all__ = [
    "MonteCarloConfig",
    "MonteCarloReport",
    "ReplayResult",
    "TradeSpec",
    "calibration_report",
    "passes_go_live_gate",
    "replay_scoring",
    "simulate_strategy",
]
