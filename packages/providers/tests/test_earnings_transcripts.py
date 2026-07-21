"""Earnings transcripts fixture-replay tests."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from finforge_core.enums import FactKind
from finforge_core.protocols import Provider
from finforge_providers.earnings_transcripts import EarningsTranscriptsProvider


def test_fetch_returns_four_segments() -> None:
    p = EarningsTranscriptsProvider()
    facts = p.fetch("MNKD")
    assert len(facts) == 4
    assert all(f.kind == FactKind.TRANSCRIPT for f in facts)


def test_prepared_remarks_and_qa_both_present() -> None:
    p = EarningsTranscriptsProvider()
    facts = p.fetch("MNKD")
    segments = {f.segment for f in facts}
    assert segments == {"prepared_remarks", "qa"}


def test_speaker_roles() -> None:
    p = EarningsTranscriptsProvider()
    facts = p.fetch("MNKD")
    roles = {f.speaker_role for f in facts}
    assert roles == {"ceo", "cfo", "analyst"}


def test_sentiment_scores_carried() -> None:
    p = EarningsTranscriptsProvider()
    facts = p.fetch("MNKD")
    ceo_prepared = next(
        f for f in facts if f.speaker_role == "ceo" and f.segment == "prepared_remarks"
    )
    assert ceo_prepared.sentiment_score == 0.45


def test_observed_at_is_the_real_call_time() -> None:
    p = EarningsTranscriptsProvider()
    facts = p.fetch("MNKD")
    assert all(f.observed_at == datetime(2026, 5, 8, 13, 30, tzinfo=UTC) for f in facts)


def test_provider_protocol_compliance() -> None:
    p: Provider = EarningsTranscriptsProvider()
    assert p.name == "earnings_transcripts"


def test_unknown_ticker_raises() -> None:
    p = EarningsTranscriptsProvider()
    with pytest.raises(FileNotFoundError):
        p.fetch("UNKNOWN_TICKER")


def test_payload_without_event_at_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    p = EarningsTranscriptsProvider()

    def fake_call(ticker: str) -> dict[str, Any]:
        return {"period": "Q1 2026", "segments": []}

    monkeypatch.setattr(p, "_call", fake_call)
    with pytest.raises(ValueError, match="event_at"):
        p.fetch("MNKD")


def test_live_fetch_raises_not_implemented(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINFORGE_FIXTURE_MODE", "0")
    p = EarningsTranscriptsProvider()
    with pytest.raises(NotImplementedError, match="paid vendor"):
        p.fetch("MNKD")
