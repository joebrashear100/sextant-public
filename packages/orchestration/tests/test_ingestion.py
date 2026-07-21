"""Catalyst-universe ingestion bridge: fail-soft, idempotency, track filtering."""

from __future__ import annotations

from datetime import UTC, date, datetime

import finforge_orchestration.ingestion as ing
from finforge_core.enums import CatalystType, Track
from finforge_core.models.facts import Catalyst, utcnow
from finforge_orchestration.ingestion import refresh_catalyst_universe
from finforge_store.db import EvidenceStore

TODAY = datetime(2026, 6, 30, 12, tzinfo=UTC)


def _store(tmp_path):  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def _catalyst(ticker: str, ctype: CatalystType, source: str) -> Catalyst:
    return Catalyst(
        ticker=ticker,
        source=source,
        fetched_at=utcnow(),
        observed_at=TODAY,
        catalyst_type=ctype,
        expected_date=date(2026, 9, 1),
        binary=True,
        notes="~ test catalyst",
    )


def _patch_connectors(monkeypatch, *, raise_index: bool = False) -> None:
    """Replace every connector's discover() with a deterministic fake."""

    def edgar_discover(self, endpoint, *, limit=50):  # type: ignore[no-untyped-def]
        ctype = {
            "merger": CatalystType.MERGER_CLOSE,
            "tender": CatalystType.TENDER_OFFER,
            "spinoff": CatalystType.SPINOFF,
            "bankruptcy": CatalystType.BANKRUPTCY_EMERGENCE,
        }[endpoint]
        return [_catalyst(endpoint.upper(), ctype, f"edgar_events:{endpoint}")]

    def court_discover(self):  # type: ignore[no-untyped-def]
        return [_catalyst("LEGL", CatalystType.ANTITRUST_DECISION, "courtlistener")]

    def index_discover(self):  # type: ignore[no-untyped-def]
        if raise_index:
            raise RuntimeError("scraper layout changed")
        return [_catalyst("INDX", CatalystType.INDEX_INCLUSION, "index_events")]

    def reg_discover(self):  # type: ignore[no-untyped-def]
        return [_catalyst("RGLA", CatalystType.REGULATORY_DECISION, "regulatory_events")]

    def biotech_discover(self, *, limit=50):  # type: ignore[no-untyped-def]
        return [_catalyst("BIOX", CatalystType.PDUFA, "biotech_events:curated")]

    monkeypatch.setattr(ing.EdgarEventsProvider, "discover", edgar_discover)
    monkeypatch.setattr(ing.CourtListenerProvider, "discover", court_discover)
    monkeypatch.setattr(ing.IndexEventsProvider, "discover", index_discover)
    monkeypatch.setattr(ing.RegulatoryEventsProvider, "discover", reg_discover)
    monkeypatch.setattr(ing.BiotechEventsProvider, "discover", biotech_discover)


def test_refresh_writes_across_all_tracks(tmp_path, monkeypatch) -> None:
    _patch_connectors(monkeypatch)
    store = _store(tmp_path)
    report = refresh_catalyst_universe(store, today=TODAY)
    # 4 edgar endpoints + court + index + regulatory + biotech = 8, all net-new.
    assert report.discovered == 8
    assert report.written == 8
    assert report.skipped_duplicate == 0
    assert report.errored_sources == []
    store.close()


def test_refresh_is_idempotent(tmp_path, monkeypatch) -> None:
    _patch_connectors(monkeypatch)
    store = _store(tmp_path)
    refresh_catalyst_universe(store, today=TODAY)
    second = refresh_catalyst_universe(store, today=TODAY)
    # Same content-hash -> every write is a no-op the second time.
    assert second.written == 0
    assert second.skipped_duplicate == 8
    store.close()


def test_refresh_is_failsoft(tmp_path, monkeypatch) -> None:
    _patch_connectors(monkeypatch, raise_index=True)
    store = _store(tmp_path)
    report = refresh_catalyst_universe(store, today=TODAY)
    # The index scraper raised; the other seven sources still wrote.
    assert "index_events" in report.errored_sources
    assert report.written == 7
    index_src = next(s for s in report.sources if s.source == "index_events")
    assert index_src.error is not None and "layout" in index_src.error
    store.close()


def test_refresh_biotech_track(tmp_path, monkeypatch) -> None:
    _patch_connectors(monkeypatch)
    store = _store(tmp_path)
    report = refresh_catalyst_universe(store, today=TODAY, tracks={Track.BIOTECH})
    # Biotech is now curated-autonomous: its own discovery connector feeds the track.
    assert [s.source for s in report.sources] == ["biotech_events"]
    assert report.written == 1
    store.close()


def test_refresh_track_filter(tmp_path, monkeypatch) -> None:
    _patch_connectors(monkeypatch)
    store = _store(tmp_path)
    report = refresh_catalyst_universe(store, today=TODAY, tracks={Track.M_AND_A})
    # Only the EDGAR merger endpoint feeds M&A.
    assert [s.source for s in report.sources] == ["edgar_events:merger"]
    assert report.written == 1
    store.close()
