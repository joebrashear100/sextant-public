"""Catalyst-universe ingestion bridge (the discovery funnel-widener).

Discovery (`discovery._binary_universe`) only ever screens catalysts *already in
the store*. The multi-track connectors can find catalysts *across the whole
market* (EDGAR full-text search, CourtListener, the index/regulatory scrapers),
but nothing called them — so the store only held the hand-seeded sample and
discovery surfaced a handful of candidates.

`refresh_catalyst_universe` is that missing bridge: it fans out across every
track's cross-issuer ``discover()`` connector, **fail-soft** (one dead source
never aborts the run), and persists each result via the idempotent
``write_fact`` (re-runs skip duplicates on content-hash). It widens only the
*top* of the funnel — the v2.0 quality screen (≥7/12, Stage-3 disqualifiers,
Stage-4 liquidity filters) downstream is untouched.

Honest limits: the scrapers are fragile (a layout change degrades that source to
empty, logged); CIK→ticker and party→ticker resolution is partial; biotech has
no free forward catalyst API, so it is fed by a human-curated CSV calendar
(``biotech_events``) refreshed manually rather than a live scraper (FF-0144).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from finforge_core.enums import Track
from finforge_core.logging import get_logger
from finforge_core.models.facts import Catalyst
from finforge_providers.biotech_events import BiotechEventsProvider
from finforge_providers.courtlistener import CourtListenerProvider
from finforge_providers.edgar_events import EdgarEventsProvider
from finforge_providers.index_events import IndexEventsProvider
from finforge_providers.regulatory_events import RegulatoryEventsProvider
from finforge_store.db import EvidenceStore
from finforge_store.writers.facts import write_fact
from pydantic import BaseModel, ConfigDict, Field

logger = get_logger("orchestration.ingestion")

# EDGAR full-text-search endpoint -> the track it feeds.
_EDGAR_ENDPOINTS: dict[str, Track] = {
    "merger": Track.M_AND_A,
    "tender": Track.TENDER_OFFER,
    "spinoff": Track.SPINOFF,
    "bankruptcy": Track.SPECIAL_SITUATION,
}


class SourceResult(BaseModel):
    """Per-connector outcome of one refresh."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source: str  # e.g. "edgar_events:merger" / "courtlistener" / "index_events"
    track: str
    discovered: int = 0
    written: int = 0
    skipped_duplicate: int = 0
    error: str | None = None


class RefreshReport(BaseModel):
    """Aggregate outcome across all connectors for one universe refresh."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    generated_at: datetime
    sources: list[SourceResult] = Field(default_factory=list)

    @property
    def discovered(self) -> int:
        return sum(s.discovered for s in self.sources)

    @property
    def written(self) -> int:
        return sum(s.written for s in self.sources)

    @property
    def skipped_duplicate(self) -> int:
        return sum(s.skipped_duplicate for s in self.sources)

    @property
    def errored_sources(self) -> list[str]:
        return [s.source for s in self.sources if s.error is not None]


def _edgar_producer(
    edgar: EdgarEventsProvider, endpoint: str, limit: int
) -> Callable[[], list[Catalyst]]:
    """Bind one EDGAR endpoint into a no-arg producer (typed; avoids a lambda)."""

    def produce() -> list[Catalyst]:
        return edgar.discover(endpoint, limit=limit)

    return produce


def _source_plan(
    tracks: set[Track] | None,
    *,
    limit_per_endpoint: int,
) -> list[tuple[str, Track, Callable[[], list[Catalyst]]]]:
    """Build the (label, track, producer) list for the enabled tracks.

    Biotech has no free forward FDA catalyst API, so it is fed by a human-curated
    calendar (``biotech_events`` -> ``config/biotech_catalysts.csv``) rather than
    a market-wide scraper — curated-autonomous, partially resolving FF-0144.
    """
    edgar = EdgarEventsProvider()
    plan: list[tuple[str, Track, Callable[[], list[Catalyst]]]] = []

    for endpoint, track in _EDGAR_ENDPOINTS.items():
        if tracks is None or track in tracks:
            plan.append(
                (
                    f"edgar_events:{endpoint}",
                    track,
                    _edgar_producer(edgar, endpoint, limit_per_endpoint),
                )
            )
    if tracks is None or Track.ANTITRUST_COURT in tracks:
        plan.append(("courtlistener", Track.ANTITRUST_COURT, CourtListenerProvider().discover))
    if tracks is None or Track.INDEX_INCLUSION in tracks:
        plan.append(("index_events", Track.INDEX_INCLUSION, IndexEventsProvider().discover))
    if tracks is None or Track.REGULATORY_NONFDA in tracks:
        plan.append(
            ("regulatory_events", Track.REGULATORY_NONFDA, RegulatoryEventsProvider().discover)
        )
    if tracks is None or Track.BIOTECH in tracks:
        plan.append(("biotech_events", Track.BIOTECH, BiotechEventsProvider().discover))
    return plan


def refresh_catalyst_universe(
    store: EvidenceStore,
    *,
    today: datetime,
    tracks: set[Track] | None = None,
    limit_per_endpoint: int = 50,
) -> RefreshReport:
    """Populate the store with cross-issuer binary catalysts from live connectors.

    For each enabled track's discovery connector: run it (fail-soft — a raising
    source is recorded as ``error`` and the sweep continues), then write every
    catalyst via the idempotent ``write_fact``. ``tracks=None`` runs every track
    that has a connector. Returns a per-source :class:`RefreshReport`.

    This only *populates* the store; it never scores, sizes, or places. Discovery
    and its quality gate run afterward, unchanged.
    """
    correlation_id = f"refresh-{today.isoformat()}"
    results: list[SourceResult] = []

    for label, track, produce in _source_plan(tracks, limit_per_endpoint=limit_per_endpoint):
        try:
            catalysts = produce()
        except Exception as exc:  # connectors are fail-soft by contract
            logger.info("refresh_source_error", source=label, error=str(exc))
            results.append(SourceResult(source=label, track=track.value, error=str(exc)))
            continue

        written = skipped = 0
        for cat in catalysts:
            res = write_fact(store, cat, correlation_id=correlation_id)
            if res.outcome == "written":
                written += 1
            elif res.outcome == "skipped_duplicate":
                skipped += 1
        logger.info(
            "refresh_source_done",
            source=label,
            discovered=len(catalysts),
            written=written,
            skipped=skipped,
        )
        results.append(
            SourceResult(
                source=label,
                track=track.value,
                discovered=len(catalysts),
                written=written,
                skipped_duplicate=skipped,
            )
        )

    return RefreshReport(generated_at=today, sources=results)
