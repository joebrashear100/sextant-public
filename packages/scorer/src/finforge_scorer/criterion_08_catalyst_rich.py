"""Criterion 8 — Catalyst-rich.

Rubric (deterministic): score the forward catalyst density of the next 90 days.

- Count of upcoming Catalyst facts in (today, today + 90d]
- Count of recent Filing facts in (today - 90d, today] of form_type 8-K
- Score = min(1.0, (catalyst_count + 8k_count / 2) / 3)
- Confidence = 1.0 (no LLM judgment; pure data)

Evidence: every Catalyst + Filing fact in scope. Provenance preserved.

Implements `finforge_core.protocols.Scorer`.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from finforge_core.models.facts import Catalyst, Filing
from finforge_core.models.scoring import CriterionScore
from finforge_core.models.state import TradingStateSnapshot

CRITERION_ID = 8
CRITERION_NAME = "catalyst_rich"
RUBRIC_VERSION = "v1.0"

_CATALYST_WINDOW_DAYS = 90
_RECENT_8K_WINDOW_DAYS = 90
_NORMALIZATION_FLOOR = 3.0


class CatalystRichScorer:
    """POC scorer. Deterministic; no LLM."""

    criterion_id = CRITERION_ID
    criterion_name = CRITERION_NAME
    rubric_version = RUBRIC_VERSION

    def __init__(self, *, today: datetime | None = None) -> None:
        self._today = today or datetime.now(tz=UTC)

    def score(self, state: TradingStateSnapshot) -> CriterionScore:
        upcoming_catalysts: list[Catalyst] = []
        recent_8ks: list[Filing] = []
        evidence: list[str] = []

        for fact in state.facts:
            if isinstance(fact, Catalyst) and self._is_upcoming(fact):
                upcoming_catalysts.append(fact)
                evidence.append(fact.content_hash)
            elif isinstance(fact, Filing) and fact.form_type == "8-K" and self._is_recent(fact):
                recent_8ks.append(fact)
                evidence.append(fact.content_hash)

        catalyst_count = len(upcoming_catalysts)
        eightk_count = len(recent_8ks)
        weighted = catalyst_count + (eightk_count / 2.0)
        score = min(1.0, weighted / _NORMALIZATION_FLOOR)

        rationale = (
            f"{catalyst_count} upcoming catalysts in next "
            f"{_CATALYST_WINDOW_DAYS} days; {eightk_count} 8-K filings in last "
            f"{_RECENT_8K_WINDOW_DAYS} days. Weighted = {weighted:.1f}; "
            f"normalized to {score:.2f}."
        )
        return CriterionScore(
            criterion_id=CRITERION_ID,
            criterion_name=CRITERION_NAME,
            score=score,
            confidence=1.0,
            evidence_fact_ids=evidence,
            rubric_version=RUBRIC_VERSION,
            rationale=rationale,
        )

    def _is_upcoming(self, catalyst: Catalyst) -> bool:
        target = catalyst.confirmed_date or catalyst.expected_date
        if target is None:
            return False
        target_dt = datetime.combine(target, datetime.min.time(), tzinfo=UTC)
        delta = target_dt - self._today
        return timedelta(0) < delta <= timedelta(days=_CATALYST_WINDOW_DAYS)

    def _is_recent(self, filing: Filing) -> bool:
        delta = self._today - filing.filed_at
        return timedelta(0) <= delta <= timedelta(days=_RECENT_8K_WINDOW_DAYS)
