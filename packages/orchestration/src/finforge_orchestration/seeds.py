"""Per-track demo seeders (T7).

Write one clearly-synthetic worked example per asymmetric-event track so a fresh
store returns something for ``finforge discover --track <x>`` (and so the
multi-track path is exercisable offline). This is **not** production data — the
source is ``seed:demo`` and the tickers are placeholders.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

from finforge_core.enums import CatalystType, Track
from finforge_core.models.facts import Catalyst, FundamentalMetric, Quote
from finforge_store.db import EvidenceStore
from finforge_store.writers.facts import write_fact

# track -> (placeholder ticker, catalyst type, posture-bearing notes)
_EXAMPLES: dict[Track, tuple[str, CatalystType, str]] = {
    Track.M_AND_A: (
        "DEAL",
        CatalystType.MERGER_CLOSE,
        "definitive all-cash merger agreement signed",
    ),
    Track.TENDER_OFFER: ("TNDR", CatalystType.TENDER_OFFER, "all-cash tender offer commenced"),
    Track.ANTITRUST_COURT: (
        "LEGL",
        CatalystType.ANTITRUST_DECISION,
        "FTC consent decree expected; settlement reached",
    ),
    Track.SPINOFF: ("SPIN", CatalystType.SPINOFF, "Form 10 effective; record date set"),
    Track.INDEX_INCLUSION: (
        "INDX",
        CatalystType.INDEX_INCLUSION,
        "confirmed addition to the index; will be added",
    ),
    Track.SPECIAL_SITUATION: (
        "BNKR",
        CatalystType.BANKRUPTCY_EMERGENCE,
        "plan confirmed; confirmation order entered",
    ),
    Track.REGULATORY_NONFDA: (
        "RGLA",
        CatalystType.REGULATORY_DECISION,
        "CHMP positive opinion expected; recommendation",
    ),
}


def seed_track_example(
    store: EvidenceStore, track: Track, *, today: datetime, days_out: int = 90
) -> str:
    """Seed one binary catalyst + a liquid quote (+ a cash floor) for ``track``."""
    ticker, ctype, notes = _EXAMPLES[track]
    write_fact(
        store,
        Catalyst(
            ticker=ticker,
            source="seed:demo",
            fetched_at=today,
            observed_at=today,
            catalyst_type=ctype,
            expected_date=(today + timedelta(days=days_out)).date(),
            binary=True,
            notes=notes,
        ),
    )
    write_fact(
        store,
        Quote(
            ticker=ticker,
            source="seed:demo",
            fetched_at=today,
            observed_at=today,
            price=Decimal("20"),
            volume=2_000_000,  # $40M ADV clears the Stage-4 liquidity filter
        ),
    )
    write_fact(
        store,
        FundamentalMetric(
            ticker=ticker,
            source="seed:demo",
            fetched_at=today,
            observed_at=today,
            metric_name="cash",
            metric_value=Decimal("400000000"),
            period="TTM",
        ),
    )
    write_fact(
        store,
        FundamentalMetric(
            ticker=ticker,
            source="seed:demo",
            fetched_at=today,
            observed_at=today,
            metric_name="shares_outstanding",
            metric_value=Decimal("100000000"),
            period="TTM",
        ),
    )
    return ticker


def seed_demo_universe(
    store: EvidenceStore, *, today: datetime, tracks: set[Track] | None = None
) -> list[str]:
    """Seed one example per (non-biotech) track; returns the seeded tickers."""
    chosen = tracks if tracks is not None else set(_EXAMPLES)
    return [seed_track_example(store, t, today=today) for t in _EXAMPLES if t in chosen]
