"""finforge orchestration — typed state machines wrapping providers/scorer/agents.

POC uses a hand-rolled sequential graph (no LangGraph dependency yet). MVP graph
adds the full agent topology (4 analysts + bull/bear + trader + risk + portfolio).
LangGraph swap (FF-0053) is the next refactor when the bull/bear debate becomes
multi-round.
"""

from finforge_orchestration.graphs.mvp import MVPGraph, run_mvp
from finforge_orchestration.graphs.poc import POCGraph, run_poc
from finforge_orchestration.state import OrchestrationState

__all__ = ["MVPGraph", "OrchestrationState", "POCGraph", "run_mvp", "run_poc"]
