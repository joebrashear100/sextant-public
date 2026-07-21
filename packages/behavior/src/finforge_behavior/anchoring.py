"""L-001 Anchoring detector — refusing to sell below basis past invalidation.

POC: scaffold — full impl needs Position.invalidation typed thresholds + price
history. Phase 3 P3-D (FF-0097) wires this in.
"""

from __future__ import annotations

from datetime import UTC, datetime

from finforge_store.db import EvidenceStore

from finforge_behavior.flag import BehavioralFlag


def detect_anchoring(
    store: EvidenceStore,
    *,
    now: datetime | None = None,
) -> BehavioralFlag | None:
    """Phase 3 stub.

    Real impl looks for positions where:
      1. current_price < cost_basis
      2. an explicit invalidation threshold (e.g. price_below) has been crossed
      3. position is held > N days past the breach
    """
    _ = now or datetime.now(tz=UTC)
    return None
