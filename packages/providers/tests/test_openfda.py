"""openFDA fixture-replay tests."""

from __future__ import annotations

from datetime import date

import pytest
from finforge_core.enums import CatalystType, FactKind
from finforge_core.protocols import Provider
from finforge_providers.openfda import OpenFDAProvider


def test_fetch_returns_catalysts() -> None:
    p = OpenFDAProvider()
    facts = p.fetch("MNKD")
    assert len(facts) == 2
    assert all(f.kind == FactKind.CATALYST for f in facts)


def test_pdufa_event_present() -> None:
    p = OpenFDAProvider()
    facts = p.fetch("MNKD")
    pdufa = next(f for f in facts if f.catalyst_type == CatalystType.PDUFA)
    assert pdufa.binary is True
    assert pdufa.expected_date == date(2026, 10, 31)


def test_advcom_event_present() -> None:
    p = OpenFDAProvider()
    facts = p.fetch("MNKD")
    advcom = next(f for f in facts if f.catalyst_type == CatalystType.FDA_ADVCOM)
    assert advcom.binary is False
    assert advcom.expected_date == date(2026, 9, 15)


def test_provider_protocol_compliance() -> None:
    p: Provider = OpenFDAProvider()
    assert p.name == "openfda"


def test_unknown_ticker_raises() -> None:
    p = OpenFDAProvider()
    with pytest.raises(FileNotFoundError):
        p.fetch("UNKNOWN_TICKER")
