"""Biotech curated-calendar provider — parse, type-mapping, fail-soft, window."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from finforge_core.enums import CatalystType
from finforge_core.protocols import Provider
from finforge_providers.biotech_events import BiotechEventsProvider

_HEADER = "ticker,drug,catalyst_type,expected_date,notes\n"

# Repo-root shipped calendar, resolved from this test's location (deterministic
# regardless of install layout).
_SHIPPED = Path(__file__).resolve().parents[3] / "config" / "biotech_catalysts.csv"


def _write(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "cal.csv"
    path.write_text(_HEADER + body, encoding="utf-8")
    return path


def test_discover_parses_curated_rows(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "MNKD,Afrezza Peds,pdufa,2026-07-26,inhaled insulin; source X\n"
        "vera,Atacicept,pdufa,2026-07-07,IgAN\n",
    )
    cats = BiotechEventsProvider(calendar_path=path).discover()
    assert len(cats) == 2
    first = cats[0]
    assert first.ticker == "MNKD"
    assert first.binary is True
    assert first.source == "biotech_events:curated"
    assert first.expected_date == date(2026, 7, 26)
    assert first.notes == "Afrezza Peds: inhaled insulin; source X"
    # Ticker is upper-cased even when the CSV row is lowercase.
    assert cats[1].ticker == "VERA"


def test_catalyst_type_mapping(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "AAA,DrugA,pdufa,2026-08-01,n\n"
        "BBB,DrugB,fda_advcom,2026-08-02,n\n"
        "CCC,DrugC,trial_readout,2026-08-03,n\n",
    )
    cats = BiotechEventsProvider(calendar_path=path).discover()
    by_ticker = {c.ticker: c.catalyst_type for c in cats}
    assert by_ticker == {
        "AAA": CatalystType.PDUFA,
        "BBB": CatalystType.FDA_ADVCOM,
        "CCC": CatalystType.TRIAL_READOUT,
    }


def test_malformed_rows_are_skipped_failsoft(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "GOOD,DrugG,pdufa,2026-09-01,ok\n"
        ",DrugBlank,pdufa,2026-09-02,blank ticker\n"
        "BADT,DrugX,earnings,2026-09-03,unknown type\n"
        "BADD,DrugY,pdufa,not-a-date,bad date\n"
        "BADD2,DrugZ,pdufa,2026-13-99,impossible date\n",
    )
    cats = BiotechEventsProvider(calendar_path=path).discover()
    # Only the one valid row survives; no exception is raised.
    assert [c.ticker for c in cats] == ["GOOD"]


def test_limit_caps_results(tmp_path: Path) -> None:
    body = "".join(f"T{i},D{i},pdufa,2026-08-0{i},n\n" for i in range(1, 6))
    path = _write(tmp_path, body)
    cats = BiotechEventsProvider(calendar_path=path).discover(limit=2)
    assert len(cats) == 2


def test_missing_file_returns_empty(tmp_path: Path) -> None:
    provider = BiotechEventsProvider(calendar_path=tmp_path / "nope.csv")
    assert provider.discover() == []


def test_comment_and_blank_lines_ignored(tmp_path: Path) -> None:
    path = tmp_path / "cal.csv"
    path.write_text(
        "# provenance header\n"
        "\n"
        + _HEADER
        + "MNKD,Afrezza,pdufa,2026-07-26,ok\n"
        + "\n"
        + "# trailing comment\n",
        encoding="utf-8",
    )
    cats = BiotechEventsProvider(calendar_path=path).discover()
    assert [c.ticker for c in cats] == ["MNKD"]


def test_fetch_filters_by_ticker(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "MNKD,DrugA,pdufa,2026-07-26,n\nVERA,DrugB,pdufa,2026-07-07,n\n",
    )
    provider = BiotechEventsProvider(calendar_path=path)
    assert [c.ticker for c in provider.fetch("mnkd")] == ["MNKD"]


def test_env_override_resolves_path(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    path = _write(tmp_path, "MNKD,Afrezza,pdufa,2026-07-26,ok\n")
    monkeypatch.setenv("FINFORGE_BIOTECH_CALENDAR", str(path))
    # No explicit calendar_path -> the env override wins in _resolve_calendar_path.
    cats = BiotechEventsProvider().discover()
    assert [c.ticker for c in cats] == ["MNKD"]


def test_provider_protocol_compliance() -> None:
    p: Provider = BiotechEventsProvider()
    assert p.name == "biotech_events"


def test_shipped_calendar_is_valid() -> None:
    # The committed calendar parses, is non-trivial, all-binary, all three biotech
    # types only, and includes MNKD's real next catalyst.
    cats = BiotechEventsProvider(calendar_path=_SHIPPED).discover(limit=1000)
    assert len(cats) >= 20
    assert all(c.binary for c in cats)
    assert {c.catalyst_type for c in cats} <= {
        CatalystType.PDUFA,
        CatalystType.FDA_ADVCOM,
        CatalystType.TRIAL_READOUT,
    }
    assert "MNKD" in {c.ticker for c in cats}


def test_default_resolution_finds_shipped_calendar() -> None:
    # No explicit path: the walk-up resolver locates the repo-root config file.
    cats = BiotechEventsProvider().discover(limit=5)
    assert len(cats) >= 1
