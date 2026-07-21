"""Discovery: screen a universe for net-new binary-catalyst trades.

The discovery pass answers a recurring operator question:

    "What net-new binary trades clear the 7-of-12 scorecard bar?"

It is deliberately store-driven and deterministic — no live network, no LLM —
so it replays identically given the same evidence. The pipeline is:

1. **Universe** — every ticker with an upcoming *binary* catalyst inside the
   look-ahead window (or an explicit ticker list).
2. **Net-new filter** — drop tickers that already carry a recommendation in the
   store (i.e. already on the book); what's left is genuinely new.
3. **Score** — run the full 12-criterion scorecard against each candidate's
   current evidence.
4. **Qualify** — a candidate clears the bar when at least ``min_criteria_passed``
   of the 12 criteria score at or above ``pass_threshold`` (default 7/12).

Qualifying candidates are ranked best-first. Scorecard runs are persisted by
default so each result is traceable via ``finforge trace`` / ``view scorecards``.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime

from finforge_core.models.scoring import ScorecardRun
from finforge_core.models.state import TradingStateSnapshot
from finforge_scorer.aggregate import aggregate_full_scorecard
from finforge_store.db import EvidenceStore
from finforge_store.queries.facts import find_facts_by_ticker
from finforge_store.writers.scoring import write_scorecard_run
from pydantic import BaseModel, ConfigDict, Field

DEFAULT_PASS_THRESHOLD = 0.5
DEFAULT_MIN_CRITERIA = 7
TOTAL_CRITERIA = 12
DEFAULT_DAYS_AHEAD = 180


class BinaryCatalyst(BaseModel):
    """The nearest upcoming binary catalyst that put a ticker in the universe."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ticker: str
    catalyst_type: str
    event_date: date
    days_out: int
    notes: str = ""


class DiscoveryCandidate(BaseModel):
    """One scored candidate from a discovery pass."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ticker: str
    catalyst: BinaryCatalyst
    aggregate_score: float
    criteria_passed: int
    criteria_total: int
    qualifies: bool
    scorecard_run_id: str
    passed_criteria_ids: list[int] = Field(default_factory=list)
    failed_criteria_ids: list[int] = Field(default_factory=list)


class DiscoveryReport(BaseModel):
    """Result of a discovery pass over the candidate universe."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    generated_at: datetime
    days_ahead: int
    pass_threshold: float
    min_criteria_passed: int
    criteria_total: int
    universe_size: int
    excluded_existing: list[str] = Field(default_factory=list)
    candidates: list[DiscoveryCandidate] = Field(default_factory=list)

    @property
    def qualifying(self) -> list[DiscoveryCandidate]:
        """Candidates that cleared the N-of-12 bar, best-first."""
        return [c for c in self.candidates if c.qualifies]


def _existing_tickers(store: EvidenceStore) -> set[str]:
    """Tickers already on the book (any recommendation exists)."""
    rows = store.conn.execute("SELECT DISTINCT ticker FROM recommendations").fetchall()
    return {r["ticker"] for r in rows}


def _binary_universe(
    store: EvidenceStore,
    *,
    today: date,
    days_ahead: int,
) -> dict[str, BinaryCatalyst]:
    """Map ticker -> nearest upcoming binary catalyst inside the window.

    A ticker enters the universe iff it has at least one ``binary`` catalyst
    fact whose expected/confirmed date is between today and ``days_ahead``.
    When several qualify, the soonest one is kept.
    """
    rows = store.conn.execute(
        "SELECT ticker, payload_json FROM facts WHERE kind = 'catalyst' "
        "ORDER BY observed_at DESC LIMIT 1000"
    ).fetchall()
    universe: dict[str, BinaryCatalyst] = {}
    for row in rows:
        payload = json.loads(row["payload_json"])
        if not payload.get("binary", False):
            continue
        raw_date = payload.get("expected_date") or payload.get("confirmed_date")
        if not raw_date:
            continue
        try:
            event_date = date.fromisoformat(raw_date)
        except ValueError:
            continue
        days_out = (event_date - today).days
        if not 0 <= days_out <= days_ahead:
            continue
        candidate = BinaryCatalyst(
            ticker=row["ticker"],
            catalyst_type=str(payload.get("catalyst_type", "other")),
            event_date=event_date,
            days_out=days_out,
            notes=str(payload.get("notes") or ""),
        )
        existing = universe.get(candidate.ticker)
        if existing is None or candidate.days_out < existing.days_out:
            universe[candidate.ticker] = candidate
    return universe


def _score_candidate(
    store: EvidenceStore,
    *,
    catalyst: BinaryCatalyst,
    today: datetime,
    pass_threshold: float,
    min_criteria_passed: int,
    persist: bool,
) -> DiscoveryCandidate:
    facts = find_facts_by_ticker(store, catalyst.ticker, limit=500)
    snapshot = TradingStateSnapshot(
        snapshot_id=f"discovery-{catalyst.ticker}-{uuid.uuid4()}",
        ticker=catalyst.ticker,
        as_of=today,
        facts=facts,
    )
    run: ScorecardRun = aggregate_full_scorecard(
        ticker=catalyst.ticker,
        state=snapshot,
        today=today,
    )
    if persist:
        write_scorecard_run(store, run)

    passed = [cs.criterion_id for cs in run.criterion_scores if cs.score >= pass_threshold]
    failed = [cs.criterion_id for cs in run.criterion_scores if cs.score < pass_threshold]
    return DiscoveryCandidate(
        ticker=catalyst.ticker,
        catalyst=catalyst,
        aggregate_score=run.aggregate_score,
        criteria_passed=len(passed),
        criteria_total=len(run.criterion_scores),
        qualifies=len(passed) >= min_criteria_passed,
        scorecard_run_id=run.scorecard_run_id,
        passed_criteria_ids=sorted(passed),
        failed_criteria_ids=sorted(failed),
    )


def discover_binary_trades(
    store: EvidenceStore,
    *,
    today: datetime | None = None,
    tickers: list[str] | None = None,
    days_ahead: int = DEFAULT_DAYS_AHEAD,
    pass_threshold: float = DEFAULT_PASS_THRESHOLD,
    min_criteria_passed: int = DEFAULT_MIN_CRITERIA,
    exclude_existing: bool = True,
    persist: bool = True,
) -> DiscoveryReport:
    """Screen for net-new binary trades clearing the N-of-12 bar.

    Args:
        store: Evidence store to read facts/recommendations from and (optionally)
            persist scorecard runs to.
        today: Reference time; defaults to now (UTC). Threaded into the scorers
            so the pass is reproducible.
        tickers: Explicit universe override. When ``None`` the universe is every
            ticker with an upcoming binary catalyst in the look-ahead window.
        days_ahead: Catalyst look-ahead window in days.
        pass_threshold: A criterion "passes" when its score is >= this value.
        min_criteria_passed: Minimum passing criteria to qualify (the "7" in 7/12).
        exclude_existing: Drop tickers that already carry a recommendation
            (the "net new" filter).
        persist: Write each candidate's scorecard run to the store for tracing.

    Returns:
        A :class:`DiscoveryReport`. ``candidates`` is ranked best-first
        (qualifying first, then by criteria passed, then aggregate score).
    """
    now = today or datetime.now(tz=UTC)
    today_date = now.date()

    if tickers is not None:
        universe = {
            t.upper(): BinaryCatalyst(
                ticker=t.upper(),
                catalyst_type="explicit",
                event_date=today_date,
                days_out=0,
                notes="explicit ticker (universe override)",
            )
            for t in tickers
        }
    else:
        universe = _binary_universe(store, today=today_date, days_ahead=days_ahead)

    existing = _existing_tickers(store) if exclude_existing else set()
    excluded = sorted(t for t in universe if t in existing)

    candidates = [
        _score_candidate(
            store,
            catalyst=catalyst,
            today=now,
            pass_threshold=pass_threshold,
            min_criteria_passed=min_criteria_passed,
            persist=persist,
        )
        for ticker, catalyst in sorted(universe.items())
        if ticker not in existing
    ]
    candidates.sort(
        key=lambda c: (c.qualifies, c.criteria_passed, c.aggregate_score),
        reverse=True,
    )

    return DiscoveryReport(
        generated_at=now,
        days_ahead=days_ahead,
        pass_threshold=pass_threshold,
        min_criteria_passed=min_criteria_passed,
        criteria_total=TOTAL_CRITERIA,
        universe_size=len(universe),
        excluded_existing=excluded,
        candidates=candidates,
    )


def render_discovery_report(report: DiscoveryReport) -> str:
    """Render a discovery report as operator-facing markdown."""
    lines: list[str] = []
    bar = f"{report.min_criteria_passed}/{report.criteria_total}"
    lines.append(f"# Discovery — net-new binary trades ({bar})")
    lines.append("")
    lines.append(
        f"> Generated {report.generated_at.isoformat()} · "
        f"window {report.days_ahead}d · "
        f"bar ≥{bar} criteria @ score≥{report.pass_threshold:g}"
    )
    lines.append("")
    lines.append(
        f"Universe: {report.universe_size} binary-catalyst ticker(s); "
        f"{len(report.excluded_existing)} already on book; "
        f"{len(report.candidates)} net-new screened; "
        f"**{len(report.qualifying)} qualifying**."
    )
    lines.append("")

    if not report.qualifying:
        lines.append("_No net-new binary trades cleared the bar in this window._")
    else:
        lines.append("| Ticker | Catalyst | Date | T-? | Criteria | Aggregate |")
        lines.append("|---|---|---|---|---|---|")
        for c in report.qualifying:
            lines.append(
                f"| {c.ticker} | {c.catalyst.catalyst_type} | {c.catalyst.event_date} "
                f"| T-{c.catalyst.days_out} | {c.criteria_passed}/{c.criteria_total} "
                f"| {c.aggregate_score:.3f} |"
            )
    lines.append("")

    near_miss = [c for c in report.candidates if not c.qualifies]
    if near_miss:
        lines.append("## Screened but below bar")
        lines.append("")
        lines.append("| Ticker | Criteria | Aggregate | Missing |")
        lines.append("|---|---|---|---|")
        for c in near_miss:
            missing = ", ".join(str(i) for i in c.failed_criteria_ids) or "—"
            lines.append(
                f"| {c.ticker} | {c.criteria_passed}/{c.criteria_total} "
                f"| {c.aggregate_score:.3f} | {missing} |"
            )
        lines.append("")

    if report.excluded_existing:
        lines.append("_Excluded (already on book): " + ", ".join(report.excluded_existing) + "._")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"
