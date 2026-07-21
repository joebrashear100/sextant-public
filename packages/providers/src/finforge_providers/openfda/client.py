"""openFDA adapter — POC fixture-replay only.

Emits Catalyst facts (PDUFA acknowledgements, advisory committee dates) for
drugs tied to the sponsor ticker. Live openFDA HTTP integration is MVP-scoped
(FF-0029).
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from importlib.resources import files
from pathlib import Path
from typing import Any

from finforge_core.enums import CatalystType
from finforge_core.logging import get_logger
from finforge_core.models.facts import Catalyst, utcnow

from finforge_providers._common import fixture_mode_active

logger = get_logger("providers.openfda")

_CATALYST_TYPE_MAP: dict[str, CatalystType] = {
    "pdufa": CatalystType.PDUFA,
    "fda_advcom": CatalystType.FDA_ADVCOM,
    "ftc_decision": CatalystType.FTC_DECISION,
    "earnings": CatalystType.EARNINGS,
    "trial_readout": CatalystType.TRIAL_READOUT,
    "analyst_day": CatalystType.ANALYST_DAY,
    "investor_day": CatalystType.INVESTOR_DAY,
    "product_launch": CatalystType.PRODUCT_LAUNCH,
    "guidance": CatalystType.GUIDANCE,
    "other": CatalystType.OTHER,
}


def _fixture_path(ticker: str, endpoint: str) -> Path:
    base = files("finforge_providers").joinpath("openfda").joinpath("fixtures")
    return Path(str(base.joinpath(f"{ticker.upper()}_{endpoint}.json")))


def _parse_date(raw: str | None) -> date | None:
    if raw is None:
        return None
    return date.fromisoformat(raw)


class OpenFDAProvider:
    """Implements core.protocols.Provider."""

    name = "openfda"

    def fetch(self, ticker: str) -> list[Catalyst]:
        payload = self._call("events", ticker)
        out: list[Catalyst] = []
        for event in payload["events"]:
            observed = datetime.fromisoformat(event["observed_at"])
            if observed.tzinfo is None:
                observed = observed.replace(tzinfo=UTC)
            ctype = _CATALYST_TYPE_MAP.get(event["catalyst_type"], CatalystType.OTHER)
            out.append(
                Catalyst(
                    ticker=ticker.upper(),
                    source=f"{self.name}:events",
                    fetched_at=utcnow(),
                    observed_at=observed,
                    catalyst_type=ctype,
                    expected_date=_parse_date(event.get("expected_date")),
                    confirmed_date=_parse_date(event.get("confirmed_date")),
                    binary=bool(event.get("binary", False)),
                    expected_magnitude_pct=event.get("expected_magnitude_pct"),
                    notes=event.get("notes"),
                )
            )
        return out

    def _call(self, endpoint: str, ticker: str) -> dict[str, Any]:
        if fixture_mode_active():
            path = _fixture_path(ticker, endpoint)
            if not path.exists():
                raise FileNotFoundError(
                    f"Fixture missing for {ticker} {endpoint}: expected {path}."
                )
            return json.loads(path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]
        # openFDA serves *historical* drug labels, adverse events, and
        # enforcement reports — it does NOT publish a forward PDUFA / advisory-
        # committee calendar, which is what this provider's Catalyst events
        # represent. A faithful live feed therefore needs a different source (a
        # curated catalyst calendar / BioPharmaCatalyst-style feed), tracked as a
        # follow-up. Kept fixture-only rather than faking a non-existent endpoint.
        raise NotImplementedError(
            "openFDA has no forward PDUFA/catalyst-calendar endpoint; live catalyst "
            "ingestion needs a curated source (follow-up). Use FINFORGE_FIXTURE_MODE=1."
        )
