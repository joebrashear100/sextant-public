"""L-004 Overtrading detector.

Fires when 30-day trade count exceeds 1.5x baseline. Baseline is the trailing
180-day mean.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from finforge_store.db import EvidenceStore

from finforge_behavior.flag import BehavioralFlag

_RECENT_WINDOW_DAYS = 30
_BASELINE_WINDOW_DAYS = 180
_THRESHOLD_RATIO = 1.5


def detect_overtrading(
    store: EvidenceStore,
    *,
    now: datetime | None = None,
) -> BehavioralFlag | None:
    end = now or datetime.now(tz=UTC)
    recent_start = end - timedelta(days=_RECENT_WINDOW_DAYS)
    baseline_start = end - timedelta(days=_BASELINE_WINDOW_DAYS)

    recent = store.conn.execute(
        "SELECT COUNT(*) AS c FROM trades WHERE executed_at >= ?",
        (recent_start.isoformat(),),
    ).fetchone()["c"]
    baseline = store.conn.execute(
        "SELECT COUNT(*) AS c FROM trades WHERE executed_at >= ? AND executed_at < ?",
        (baseline_start.isoformat(), recent_start.isoformat()),
    ).fetchone()["c"]

    if baseline == 0:
        return None
    baseline_per_30d = (
        baseline * _RECENT_WINDOW_DAYS / (_BASELINE_WINDOW_DAYS - _RECENT_WINDOW_DAYS)
    )
    if baseline_per_30d == 0:
        return None
    ratio = recent / baseline_per_30d
    if ratio < _THRESHOLD_RATIO:
        return None
    return BehavioralFlag(
        detector="overtrading",
        severity="advisory",
        pattern_id="L-004",
        title=f"Overtrading: 30d count {recent} vs baseline {baseline_per_30d:.1f}",
        rationale=(
            f"Recent trade count = {recent} (window {_RECENT_WINDOW_DAYS}d). "
            f"Baseline = {baseline_per_30d:.1f}/30d (from prior {_BASELINE_WINDOW_DAYS}d). "
            f"Ratio = {ratio:.2f}x (threshold = {_THRESHOLD_RATIO}x)."
        ),
    )
