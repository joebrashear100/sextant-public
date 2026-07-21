"""finforge behavior detection — surfaces patterns rather than blocks them.

Each detector emits a `BehavioralFlag` (P1 advisory) when its pattern fires.
Detectors are read-only over the trades / positions / facts tables. They do
not block actions; the rule engine handles blocking.
"""

from finforge_behavior.anchoring import detect_anchoring
from finforge_behavior.cooling_off import detect_cooling_off
from finforge_behavior.flag import BehavioralFlag
from finforge_behavior.loss_aversion import detect_loss_aversion
from finforge_behavior.narrative_momentum import detect_narrative_momentum
from finforge_behavior.overtrading import detect_overtrading

__all__ = [
    "BehavioralFlag",
    "detect_anchoring",
    "detect_cooling_off",
    "detect_loss_aversion",
    "detect_narrative_momentum",
    "detect_overtrading",
]
