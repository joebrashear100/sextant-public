"""ClinicalTrials.gov adapter — POC fixture-replay only.

Emits TrialUpdate facts for a sponsor's active studies. Live ctgov v2 API
integration is MVP-scoped (FF-0028).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from importlib.resources import files
from pathlib import Path
from typing import Any, Literal, cast

from finforge_core.logging import get_logger
from finforge_core.models.facts import TrialUpdate, utcnow

from finforge_providers._common import fixture_mode_active

logger = get_logger("providers.ctgov")

_PHASES: frozenset[str] = frozenset({"Phase 1", "Phase 2", "Phase 3", "Phase 4", "N/A"})

PhaseLiteral = Literal["Phase 1", "Phase 2", "Phase 3", "Phase 4", "N/A"]


def _fixture_path(ticker: str, endpoint: str) -> Path:
    base = files("finforge_providers").joinpath("ctgov").joinpath("fixtures")
    return Path(str(base.joinpath(f"{ticker.upper()}_{endpoint}.json")))


def _coerce_phase(raw: str) -> PhaseLiteral:
    if raw not in _PHASES:
        raise ValueError(f"Unrecognized trial phase: {raw!r}")
    return cast(PhaseLiteral, raw)


class CTGovProvider:
    """Implements core.protocols.Provider."""

    name = "ctgov"

    def fetch(self, ticker: str) -> list[TrialUpdate]:
        payload = self._call("studies", ticker)
        out: list[TrialUpdate] = []
        for study in payload["studies"]:
            updated_at = datetime.fromisoformat(study["last_update_posted"])
            if updated_at.tzinfo is None:
                updated_at = updated_at.replace(tzinfo=UTC)
            out.append(
                TrialUpdate(
                    ticker=ticker.upper(),
                    source=f"{self.name}:studies",
                    fetched_at=utcnow(),
                    observed_at=updated_at,
                    nct_id=study["nct_id"],
                    indication=study["indication"],
                    phase=_coerce_phase(study["phase"]),
                    status=study["status"],
                    primary_endpoint_met=study.get("primary_endpoint_met"),
                    update_summary=study.get("update_summary"),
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
        # The ClinicalTrials.gov v2 API is public and keyed by *sponsor*, not by
        # ticker. A faithful live fetch needs a ticker -> sponsor-name resolver
        # (the same sponsor<->ticker mapping tracked as FF-0144); without it a
        # live call cannot select the right studies. Kept fixture-only until that
        # lands rather than guessing the sponsor from the ticker.
        raise NotImplementedError(
            "Live ClinicalTrials.gov fetch needs ticker->sponsor resolution (FF-0144); "
            "use FINFORGE_FIXTURE_MODE=1 until then."
        )
