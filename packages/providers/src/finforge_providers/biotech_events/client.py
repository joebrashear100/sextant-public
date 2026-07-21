"""Curated biotech catalyst calendar (T-C2) — the biotech track's discovery feed.

Biotech is the one asymmetric track with no free forward catalyst API: openFDA
serves only historical labels/adverse events (FF-0029) and the ctgov sponsor
resolver is blocked (FF-0144). A human-curated CSV closes that gap without
solving either — the file *is* the ticker<->drug<->date mapping.

``discover()`` reads ``config/biotech_catalysts.csv`` (columns:
``ticker,drug,catalyst_type,expected_date,notes``) via stdlib ``csv.DictReader``
and emits binary :class:`Catalyst` facts. ``catalyst_type`` maps to the three
biotech catalyst types the track routes (``pdufa`` / ``fda_advcom`` /
``trial_readout``) exactly like ``openfda._CATALYST_TYPE_MAP``. Malformed rows
(bad date, unknown type, blank ticker) are skipped with a structlog warning —
one bad row never aborts the sweep. The file is human-maintained and refreshed
manually; a follow-on ADR tracks an automated FDA scraper.
"""

from __future__ import annotations

import csv
import os
from datetime import date
from importlib.resources import files
from pathlib import Path

from finforge_core.enums import CatalystType
from finforge_core.logging import get_logger
from finforge_core.models.facts import Catalyst, utcnow

logger = get_logger("providers.biotech_events")

_CALENDAR_FILENAME = "biotech_catalysts.csv"
_ENV_OVERRIDE = "FINFORGE_BIOTECH_CALENDAR"
_EXPECTED_COLUMNS = frozenset({"ticker", "drug", "catalyst_type", "expected_date", "notes"})

# Curated string -> CatalystType, mirroring openfda._CATALYST_TYPE_MAP. Only the
# three biotech binary types the track (tracks.py) routes are accepted; anything
# else is a curation error and the row is skipped.
_CATALYST_TYPE_MAP: dict[str, CatalystType] = {
    "pdufa": CatalystType.PDUFA,
    "fda_advcom": CatalystType.FDA_ADVCOM,
    "trial_readout": CatalystType.TRIAL_READOUT,
}


def _resolve_calendar_path() -> Path | None:
    """Locate ``config/biotech_catalysts.csv`` (repo-root config dir).

    Resolution order: explicit ``FINFORGE_BIOTECH_CALENDAR`` env override, then a
    walk up from this module toward the repo root looking for
    ``config/biotech_catalysts.csv``, then a CWD-relative ``config/`` fallback
    (mirroring how the CLI treats ``data/evidence.db``).
    """
    override = os.environ.get(_ENV_OVERRIDE)
    if override:
        return Path(override)
    here = Path(str(files("finforge_providers")))
    for parent in [here, *here.parents]:
        candidate = parent / "config" / _CALENDAR_FILENAME
        if candidate.exists():
            return candidate
    cwd_candidate = Path("config") / _CALENDAR_FILENAME
    return cwd_candidate if cwd_candidate.exists() else None


class BiotechEventsProvider:
    """Implements core.protocols.Provider; emits curated ``Catalyst`` facts."""

    name = "biotech_events"

    def __init__(self, *, calendar_path: Path | None = None) -> None:
        self._calendar_path = calendar_path

    def discover(self, *, limit: int = 50) -> list[Catalyst]:
        """Parse the curated calendar into binary biotech ``Catalyst`` facts.

        Fail-soft throughout: a missing file logs a warning and returns ``[]``;
        each malformed row is skipped-and-logged so the good rows still land.
        """
        path = self._calendar_path or _resolve_calendar_path()
        if path is None or not path.exists():
            logger.warning("biotech_calendar_missing", path=str(path) if path else None)
            return []

        # Drop blank lines and ``#`` provenance headers before the DictReader,
        # exactly like derivation.load_rate_table treats the base-rate CSVs.
        lines = [
            line
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        out: list[Catalyst] = []
        for rownum, row in enumerate(csv.DictReader(lines), start=1):
            catalyst = self._row_to_catalyst(row, rownum=rownum)
            if catalyst is not None:
                out.append(catalyst)
            if len(out) >= limit:
                break
        logger.info("biotech_calendar_loaded", discovered=len(out), source=str(path))
        return out

    def fetch(self, ticker: str) -> list[Catalyst]:
        """Per-issuer view: the curated calendar rows for one ticker."""
        want = ticker.upper()
        return [c for c in self.discover(limit=1000) if c.ticker == want]

    def _row_to_catalyst(self, row: dict[str, str | None], *, rownum: int) -> Catalyst | None:
        ticker = (row.get("ticker") or "").strip().upper()
        raw_type = (row.get("catalyst_type") or "").strip().lower()
        raw_date = (row.get("expected_date") or "").strip()
        drug = (row.get("drug") or "").strip()
        note = (row.get("notes") or "").strip()

        if not ticker:
            logger.warning("biotech_row_skipped", row=rownum, reason="blank ticker")
            return None
        ctype = _CATALYST_TYPE_MAP.get(raw_type)
        if ctype is None:
            logger.warning(
                "biotech_row_skipped", row=rownum, ticker=ticker, reason=f"type={raw_type!r}"
            )
            return None
        expected = self._parse_date(raw_date)
        if expected is None:
            logger.warning(
                "biotech_row_skipped", row=rownum, ticker=ticker, reason=f"date={raw_date!r}"
            )
            return None

        detail = f"{drug}: {note}".strip(": ").strip() if (drug or note) else raw_type
        return Catalyst(
            ticker=ticker,
            source=f"{self.name}:curated",
            fetched_at=utcnow(),
            observed_at=utcnow(),
            catalyst_type=ctype,
            expected_date=expected,
            binary=True,
            notes=detail or None,
        )

    @staticmethod
    def _parse_date(raw: str) -> date | None:
        try:
            return date.fromisoformat(raw)
        except ValueError:
            return None
