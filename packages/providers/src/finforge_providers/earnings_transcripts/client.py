"""Earnings-call transcript provider (ADR-0033) — segmented remarks + Q&A.

Emits one ``Transcript`` fact per speaker segment (prepared remarks or a Q&A
exchange), tagged with role and an optional sentiment score, so downstream
consumers can gate on management tone shifts independent of the headline
EPS/revenue beat-or-miss already captured by ``EarningsEvent``.

``observed_at`` discipline: unlike a derived ratio or a 13F filing, a
transcript segment's own publication instant IS a real, known timestamp — the
call itself happened at a specific time, and the transcript is normally
published same-day. The fixture carries that real ``event_at``; there is no
period-end proxy to guard against here (contrast ``finance_toolkit``/
``holdings_13f``, where the fix is redirecting away from a period-end date).

Live transcript integration is honestly deferred: real vendors (AlphaSense,
Sentieo-style) are paid, and a scrape-based approach is fragile/ToS-risky
across issuer IR sites with no consistent format. Use
``FINFORGE_FIXTURE_MODE=1`` for POC.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from importlib.resources import files
from pathlib import Path
from typing import Any, Literal

from finforge_core.logging import get_logger
from finforge_core.models.facts import Transcript, utcnow

from finforge_providers._common import fixture_mode_active

logger = get_logger("providers.earnings_transcripts")


def _fixture_path(ticker: str) -> Path:
    base = files("finforge_providers").joinpath("earnings_transcripts").joinpath("fixtures")
    return Path(str(base.joinpath(f"{ticker.upper()}_transcript.json")))


class EarningsTranscriptsProvider:
    """Implements core.protocols.Provider."""

    name = "earnings_transcripts"

    def fetch(self, ticker: str) -> list[Transcript]:
        payload = self._call(ticker)
        event_at_raw = payload.get("event_at")
        if not event_at_raw:
            raise ValueError(
                f"earnings_transcripts payload for {ticker} missing event_at (when the "
                "call actually happened) - cannot stamp observed_at without it."
            )
        event_at = datetime.fromisoformat(event_at_raw)
        if event_at.tzinfo is None:
            event_at = event_at.replace(tzinfo=UTC)
        event_type: Literal["earnings_call", "investor_day", "conference"] = payload.get(
            "event_type", "earnings_call"
        )
        period = payload["period"]
        out: list[Transcript] = []
        for seg in payload["segments"]:
            speaker_role: Literal["ceo", "cfo", "analyst", "other", "operator"] = seg[
                "speaker_role"
            ]
            segment: Literal["prepared_remarks", "qa"] = seg["segment"]
            out.append(
                Transcript(
                    ticker=ticker.upper(),
                    source=f"{self.name}:transcript",
                    fetched_at=utcnow(),
                    observed_at=event_at,
                    event_type=event_type,
                    period=period,
                    speaker_role=speaker_role,
                    speaker_name=seg.get("speaker_name"),
                    segment=segment,
                    text=seg["text"],
                    sentiment_score=seg.get("sentiment_score"),
                )
            )
        logger.info("earnings_transcripts_fetch", ticker=ticker.upper(), n_segments=len(out))
        return out

    def _call(self, ticker: str) -> dict[str, Any]:
        if fixture_mode_active():
            path = _fixture_path(ticker)
            if not path.exists():
                raise FileNotFoundError(f"Fixture missing for {ticker} transcript: {path}.")
            return json.loads(path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]
        raise NotImplementedError(
            "Live transcript fetch needs a paid vendor (no reliable free/consistent "
            "source across issuers); use FINFORGE_FIXTURE_MODE=1 for POC."
        )
