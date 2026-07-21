"""L-003 Narrative-momentum detector.

POC: scaffold — flag adds during news-keyword spikes. Real impl needs the
news provider plus keyword extraction. Phase 3 P3-D (FF-0098).
"""

from __future__ import annotations

from datetime import UTC, datetime

from finforge_store.db import EvidenceStore

from finforge_behavior.flag import BehavioralFlag


def detect_narrative_momentum(
    store: EvidenceStore,
    *,
    now: datetime | None = None,
) -> BehavioralFlag | None:
    """Phase 3 stub.

    Real impl correlates `add` trade events with news-keyword spike windows.
    """
    _ = now or datetime.now(tz=UTC)
    return None
