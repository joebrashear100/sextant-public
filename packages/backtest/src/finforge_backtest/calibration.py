"""EV calibration: predicted P vs realized outcome (FF-0072, real implementation).

Joins graded ``order_outcomes`` (written by ``finforge reconcile``) back to the
predictions captured at trade time and answers the framework's core question —
*is the 12-point rubric finding an edge?* — four ways:

* **Per-criterion hit-rate** — of closed+resolved trades where criterion N
  earned points, how often was the catalyst favorable? (Which criteria predict.)
* **Brier score** — mean((predicted_p - win)^2) over resolved outcomes. Lower is
  better; 0.25 is what coin-flip guessing at P=0.5 scores.
* **Calibration curve** — predicted-P deciles vs realized win rate. Perfect
  calibration puts every point on the diagonal.
* **Edge summary** — average predicted EV per trade vs average realized P&L.

Honesty guard: below ``min_sample`` resolved trades the report stays empty
rather than reporting a Brier score off two data points.
"""

from __future__ import annotations

from typing import Any

from finforge_store.db import EvidenceStore
from finforge_store.queries.outcomes import closed_outcomes, criterion_hit_rows
from pydantic import BaseModel, ConfigDict, Field

_RESOLVED = ("favorable", "unfavorable")
_N_BUCKETS = 10


class CurvePoint(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    bucket_low: float
    bucket_high: float
    predicted_mean: float
    realized_win_rate: float
    n: int


class CriterionHitRate(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    criterion_id: int
    name: str
    resolved: int
    favorable: int
    hit_rate: float


class EdgeSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    n: int
    avg_predicted_ev_pct: float | None
    avg_realized_pnl_pct: float | None
    edge_delta_pct: float | None  # realized - predicted; ~0 means promises kept


class CalibrationReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    sample_size: int  # closed outcomes
    resolved_size: int  # closed AND favorably/unfavorably resolved
    overall_brier_score: float | None  # 0..1, lower is better
    per_criterion: dict[int, CriterionHitRate] = Field(default_factory=dict)
    calibration_curve: list[CurvePoint] = Field(default_factory=list)
    edge: EdgeSummary | None = None
    notes: list[str] = Field(default_factory=list)


def _brier(rows: list[tuple[float, int]]) -> float:
    return sum((p - win) ** 2 for p, win in rows) / len(rows)


def _curve(rows: list[tuple[float, int]]) -> list[CurvePoint]:
    points: list[CurvePoint] = []
    for i in range(_N_BUCKETS):
        low, high = i / _N_BUCKETS, (i + 1) / _N_BUCKETS
        bucket = [
            (p, win) for p, win in rows if low <= p < high or (i == _N_BUCKETS - 1 and p == high)
        ]
        if not bucket:
            continue
        points.append(
            CurvePoint(
                bucket_low=low,
                bucket_high=high,
                predicted_mean=sum(p for p, _ in bucket) / len(bucket),
                realized_win_rate=sum(win for _, win in bucket) / len(bucket),
                n=len(bucket),
            )
        )
    return points


def _per_criterion(store: EvidenceStore) -> dict[int, CriterionHitRate]:
    names: dict[int, str] = {}
    resolved: dict[int, int] = {}
    favorable: dict[int, int] = {}
    for row in criterion_hit_rows(store):
        if int(row["earned"]) <= 0 or str(row["catalyst_resolution"]) not in _RESOLVED:
            continue
        cid = int(row["criterion_id"])
        names[cid] = str(row["name"])
        resolved[cid] = resolved.get(cid, 0) + 1
        if str(row["catalyst_resolution"]) == "favorable":
            favorable[cid] = favorable.get(cid, 0) + 1
    return {
        cid: CriterionHitRate(
            criterion_id=cid,
            name=names[cid],
            resolved=resolved[cid],
            favorable=favorable.get(cid, 0),
            hit_rate=favorable.get(cid, 0) / resolved[cid],
        )
        for cid in sorted(resolved)
    }


def _edge(closed: list[dict[str, Any]]) -> EdgeSummary | None:
    pnl_rows = [r for r in closed if r.get("realized_pnl_pct") is not None]
    if not pnl_rows:
        return None
    avg_realized = sum(float(r["realized_pnl_pct"]) for r in pnl_rows) / len(pnl_rows)
    ev_rows = [r for r in pnl_rows if r.get("predicted_ev_pct") is not None]
    avg_predicted = (
        sum(float(r["predicted_ev_pct"]) for r in ev_rows) / len(ev_rows) if ev_rows else None
    )
    delta = (avg_realized - avg_predicted) if avg_predicted is not None else None
    return EdgeSummary(
        n=len(pnl_rows),
        avg_predicted_ev_pct=avg_predicted,
        avg_realized_pnl_pct=avg_realized,
        edge_delta_pct=delta,
    )


def calibration_report(store: EvidenceStore, *, min_sample: int = 1) -> CalibrationReport:
    """Compute the calibration report from graded outcomes in the store.

    This report measures the BINARY framework's probabilistic predictions, so it
    considers only outcomes that carry a ``predicted_p`` (mechanical lab trades,
    ingested for structure-edge learning, have none and are excluded here — their
    edge shows up in ``view structure-edge``, not the calibration curve).
    """
    binary = [r for r in closed_outcomes(store) if r.get("predicted_p") is not None]
    resolved = [
        (float(r["predicted_p"]), 1 if str(r["catalyst_resolution"]) == "favorable" else 0)
        for r in binary
        if str(r["catalyst_resolution"]) in _RESOLVED
    ]
    if len(resolved) < min_sample:
        return CalibrationReport(
            sample_size=len(binary),
            resolved_size=len(resolved),
            overall_brier_score=None,
            notes=[
                f"{len(resolved)} resolved outcome(s) < min_sample={min_sample}; "
                "report withheld until there is enough closed data to be honest.",
            ],
        )
    return CalibrationReport(
        sample_size=len(binary),
        resolved_size=len(resolved),
        overall_brier_score=_brier(resolved),
        per_criterion=_per_criterion(store),
        calibration_curve=_curve(resolved),
        edge=_edge(binary),
        notes=[],
    )
