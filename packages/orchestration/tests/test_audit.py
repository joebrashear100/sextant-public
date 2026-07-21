"""ADR-0032: the structural integrity audit — calibrated to avoid false positives."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from finforge_core.models.facts import FundamentalMetric
from finforge_orchestration.audit import (
    _cli_docs_alignment_check,
    _paper_broker_pin_check,
    _parse_quarter_end,
    run_integrity_audit,
)

NOW = datetime(2026, 7, 3, 12, tzinfo=UTC)


def _metric(*, source: str, observed_at: date, period: str) -> FundamentalMetric:
    return FundamentalMetric(
        ticker="MNKD",
        source=source,
        fetched_at=NOW,
        observed_at=datetime.combine(observed_at, datetime.min.time(), tzinfo=UTC),
        metric_name="x",
        metric_value=1,
        period=period,
        formula_version="v1",
    )


def _finding(report, name):  # type: ignore[no-untyped-def]
    return next(f for f in report.findings if f.name == name)


# --- _parse_quarter_end: only ever certain, never a guess ---------------------


@pytest.mark.parametrize(
    ("period", "expected"),
    [
        ("2025-Q4", date(2025, 12, 31)),
        ("2026-Q1", date(2026, 3, 31)),
        ("Q1 2026", date(2026, 3, 31)),
        ("Q3 2025", date(2025, 9, 30)),
    ],
)
def test_parse_quarter_end_recognized_formats(period: str, expected: date) -> None:
    assert _parse_quarter_end(period) == expected


@pytest.mark.parametrize("period", ["TTM", "30d", "FY2025", "", "garbage", "2025-Q5"])
def test_parse_quarter_end_exempts_unparseable_periods(period: str) -> None:
    # Silently exempted, not guessed at - this is the anti-false-positive design.
    assert _parse_quarter_end(period) is None


# --- period_end_lookahead: reconstructs the two real ADR-0031 bugs ------------


def test_catches_reconstructed_finance_toolkit_bug() -> None:
    # The real bug: observed_at stamped as the period's own end date.
    bad = _metric(source="finance_toolkit:ratios", observed_at=date(2026, 3, 31), period="Q1 2026")
    report = run_integrity_audit(
        now=NOW, fundamental_metrics=[bad], registered_commands=[], onboarding_doc_text=""
    )
    finding = _finding(report, "period_end_lookahead")
    assert not finding.ok
    assert finding.critical
    assert "finance_toolkit" in finding.detail


def test_catches_reconstructed_fred_bug() -> None:
    # The real bug: observed_at stamped as the reference-period date (2025-12-31
    # for Q4 2025), not the true realtime_start publication date.
    bad = _metric(source="fred:series", observed_at=date(2025, 12, 31), period="2025-Q4")
    report = run_integrity_audit(
        now=NOW, fundamental_metrics=[bad], registered_commands=[], onboarding_doc_text=""
    )
    assert not _finding(report, "period_end_lookahead").ok


def test_passes_when_observed_after_period_close() -> None:
    # The real (fixed) shape: realtime_start / source_filed_at, safely after close.
    good = _metric(source="fred:series", observed_at=date(2026, 1, 30), period="2025-Q4")
    report = run_integrity_audit(
        now=NOW, fundamental_metrics=[good], registered_commands=[], onboarding_doc_text=""
    )
    assert _finding(report, "period_end_lookahead").ok


def test_exempts_ttm_even_with_absurdly_early_observed_at() -> None:
    # Proves the exemption logic actually prevents a false positive: this would
    # be a glaring violation if TTM were (wrongly) parsed as a quarter.
    ttm = _metric(source="fundamentals:info", observed_at=date(2020, 1, 1), period="TTM")
    report = run_integrity_audit(
        now=NOW, fundamental_metrics=[ttm], registered_commands=[], onboarding_doc_text=""
    )
    assert _finding(report, "period_end_lookahead").ok


def test_one_violation_does_not_hide_behind_many_clean_facts() -> None:
    facts = [
        _metric(source="fred:series", observed_at=date(2026, 1, 30), period="2025-Q4"),
        _metric(source="finance_toolkit:ratios", observed_at=date(2026, 5, 8), period="Q1 2026"),
        _metric(source="finance_toolkit:ratios", observed_at=date(2026, 3, 31), period="Q1 2026"),
    ]
    report = run_integrity_audit(
        now=NOW, fundamental_metrics=facts, registered_commands=[], onboarding_doc_text=""
    )
    assert not report.healthy
    assert not _finding(report, "period_end_lookahead").ok


# --- paper_broker_pin: the highest-consequence check ---------------------------


def test_paper_broker_pin_passes_on_real_defaults() -> None:
    # Every real construction site in the codebase uses the class default
    # (grep-verified in ADR-0032) - this is what actually runs in production.
    finding = _paper_broker_pin_check()
    assert finding.ok
    assert finding.critical


def test_paper_broker_pin_catches_a_drifted_default(monkeypatch: pytest.MonkeyPatch) -> None:
    class _DriftedBroker:
        def __init__(self) -> None:
            self._base_url = "https://api.alpaca.markets"  # live, not paper

    monkeypatch.setattr("finforge_orchestration.brokers.alpaca.AlpacaBroker", _DriftedBroker)
    finding = _paper_broker_pin_check()
    assert not finding.ok
    assert "AlpacaBroker" in finding.detail


def test_paper_broker_pin_catches_a_construction_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    class _BrokenBroker:
        def __init__(self) -> None:
            raise RuntimeError("boom")

    monkeypatch.setattr("finforge_orchestration.brokers.alpaca.AlpacaBroker", _BrokenBroker)
    finding = _paper_broker_pin_check()
    assert not finding.ok
    assert "failed to construct" in finding.detail


# --- cli_docs_alignment: one-directional, avoids the view-kind false positive -


def test_docs_alignment_passes_when_all_commands_documented() -> None:
    doc = "See `hypothesize`, `autopilot <TICKER>`, and `doctor`."
    finding = _cli_docs_alignment_check(["hypothesize", "autopilot", "doctor"], doc)
    assert finding.ok
    assert not finding.critical  # a doc gap is a warning, not a machine failure


def test_docs_alignment_flags_undocumented_command() -> None:
    doc = "See `hypothesize` and `doctor`."
    finding = _cli_docs_alignment_check(["hypothesize", "doctor", "promote"], doc)
    assert not finding.ok
    assert "promote" in finding.detail


def test_docs_alignment_does_not_confuse_prefix_commands() -> None:
    # 'ingest' is a literal prefix of 'ingest-lab' - a naive substring check
    # would wrongly call 'ingest' documented just because 'ingest-lab' appears.
    doc = "Only `ingest-lab` is mentioned here."
    finding = _cli_docs_alignment_check(["ingest", "ingest-lab"], doc)
    assert not finding.ok
    assert finding.detail == "undocumented command(s): ingest"


def test_docs_alignment_ignores_non_command_backtick_content() -> None:
    # 'shelf' is a `view` kind, not a CLI command - must never be treated as one
    # since this check only ever receives real registered command names.
    doc = "View kinds: `shelf`, `confirmed`, `decay`. Commands: `doctor`."
    finding = _cli_docs_alignment_check(["doctor"], doc)
    assert finding.ok


# --- run_integrity_audit orchestration -----------------------------------------


def test_full_report_healthy_on_clean_inputs() -> None:
    good = _metric(source="fred:series", observed_at=date(2026, 1, 30), period="2025-Q4")
    report = run_integrity_audit(
        now=NOW,
        fundamental_metrics=[good],
        registered_commands=["doctor"],
        onboarding_doc_text="`doctor` is the watchdog.",
    )
    assert report.healthy
    assert report.run_at == NOW.isoformat()
    assert not report.failures


def test_docs_warning_alone_does_not_make_report_unhealthy() -> None:
    # Only a CRITICAL failure should fail the whole run - a doc gap is real but
    # must not block or alarm the same way a paper-pin or lookahead bug would.
    report = run_integrity_audit(
        now=NOW,
        fundamental_metrics=[],
        registered_commands=["undocumented-command"],
        onboarding_doc_text="nothing relevant here",
    )
    assert not _finding(report, "cli_docs_alignment").ok
    assert report.healthy  # still healthy overall - only a warning failed
