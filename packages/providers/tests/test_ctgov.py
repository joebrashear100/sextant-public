"""ClinicalTrials.gov fixture-replay tests."""

from __future__ import annotations

import pytest
from finforge_core.enums import FactKind
from finforge_core.protocols import Provider
from finforge_providers.ctgov import CTGovProvider


def test_fetch_returns_trial_updates() -> None:
    p = CTGovProvider()
    facts = p.fetch("MNKD")
    assert len(facts) == 2
    assert all(f.kind == FactKind.TRIAL_UPDATE for f in facts)


def test_nct_ids_well_formed() -> None:
    p = CTGovProvider()
    facts = p.fetch("MNKD")
    nct_ids = {f.nct_id for f in facts}
    assert nct_ids == {"NCT04872231", "NCT05021432"}


def test_phase_values_in_allowed_set() -> None:
    p = CTGovProvider()
    facts = p.fetch("MNKD")
    allowed = {"Phase 1", "Phase 2", "Phase 3", "Phase 4", "N/A"}
    assert all(f.phase in allowed for f in facts)


def test_provider_protocol_compliance() -> None:
    p: Provider = CTGovProvider()
    assert p.name == "ctgov"


def test_unknown_ticker_raises() -> None:
    p = CTGovProvider()
    with pytest.raises(FileNotFoundError):
        p.fetch("UNKNOWN_TICKER")
