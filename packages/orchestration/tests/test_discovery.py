"""Tests for the binary-trade discovery pass."""

from __future__ import annotations

from datetime import UTC, date, datetime

from finforge_core.enums import CatalystType
from finforge_core.enums import Recommendation as RecommendationDecision
from finforge_core.models.facts import Catalyst, Quote
from finforge_core.models.scoring import CriterionScore, Recommendation, ScorecardRun
from finforge_orchestration.discovery import (
    discover_binary_trades,
    render_discovery_report,
)
from finforge_store.db import EvidenceStore
from finforge_store.queries.scoring import get_scorecard_run
from finforge_store.writers.facts import write_fact
from finforge_store.writers.recommendations import write_recommendation
from finforge_store.writers.scoring import write_scorecard_run

TODAY = datetime(2026, 5, 15, 12, tzinfo=UTC)


def _store(tmp_path):  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def _binary_catalyst(ticker: str, *, day: date, binary: bool = True) -> Catalyst:
    return Catalyst(
        ticker=ticker,
        source="biopharmcatalyst:scrape",
        fetched_at=TODAY,
        observed_at=TODAY,
        catalyst_type=CatalystType.PDUFA,
        expected_date=day,
        binary=binary,
        notes=f"{ticker} readout",
    )


def _seed_catalyst(store: EvidenceStore, ticker: str, *, day: date, binary: bool = True) -> None:
    write_fact(store, _binary_catalyst(ticker, day=day, binary=binary))
    # A quote so the scorer has at least some evidence to chew on.
    write_fact(
        store,
        Quote(
            ticker=ticker,
            source="finnhub:quote",
            fetched_at=TODAY,
            observed_at=TODAY,
            price=5,  # type: ignore[arg-type]
        ),
    )


def _seed_recommendation(store: EvidenceStore, ticker: str) -> None:
    """Put a ticker on the book (recommendation needs a scorecard run via FK)."""
    run = ScorecardRun(
        scorecard_run_id=f"sc-{ticker}",
        ticker=ticker,
        criterion_scores=[
            CriterionScore(
                criterion_id=1,
                criterion_name="p_favorable",
                score=0.5,
                confidence=0.5,
                rubric_version="test",
                rationale="seed",
            )
        ],
        aggregate_score=0.5,
    )
    write_scorecard_run(store, run)
    write_recommendation(
        store,
        Recommendation(
            recommendation_id=f"rec-{ticker}",
            ticker=ticker,
            decision=RecommendationDecision.BUY,
            rationale="already held",
            scorecard_run_id=run.scorecard_run_id,
            confidence=0.6,
        ),
    )


def test_universe_from_binary_catalysts(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_catalyst(store, "AAA", day=date(2026, 6, 1))  # binary, in-window
    _seed_catalyst(store, "BBB", day=date(2026, 6, 1), binary=False)  # not binary
    _seed_catalyst(store, "CCC", day=date(2030, 1, 1))  # binary, out-of-window

    report = discover_binary_trades(store, today=TODAY, days_ahead=180, persist=False)

    tickers = {c.ticker for c in report.candidates}
    assert tickers == {"AAA"}
    assert report.universe_size == 1
    store.close()


def test_net_new_excludes_existing_recommendations(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_catalyst(store, "AAA", day=date(2026, 6, 1))
    _seed_catalyst(store, "ZZZ", day=date(2026, 6, 1))
    _seed_recommendation(store, "ZZZ")

    report = discover_binary_trades(store, today=TODAY, persist=False)

    screened = {c.ticker for c in report.candidates}
    assert screened == {"AAA"}
    assert report.excluded_existing == ["ZZZ"]
    store.close()


def test_include_existing_keeps_held_tickers(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_catalyst(store, "ZZZ", day=date(2026, 6, 1))
    _seed_recommendation(store, "ZZZ")

    report = discover_binary_trades(store, today=TODAY, exclude_existing=False, persist=False)
    assert {c.ticker for c in report.candidates} == {"ZZZ"}
    assert report.excluded_existing == []
    store.close()


def test_qualification_threshold(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_catalyst(store, "AAA", day=date(2026, 6, 1))

    # An impossible bar (13/12) qualifies nobody; a zero bar qualifies everybody.
    none_qual = discover_binary_trades(store, today=TODAY, min_criteria_passed=13, persist=False)
    assert none_qual.qualifying == []

    all_qual = discover_binary_trades(store, today=TODAY, min_criteria_passed=0, persist=False)
    assert len(all_qual.qualifying) == 1
    cand = all_qual.candidates[0]
    assert cand.criteria_total == 12
    assert cand.criteria_passed + len(cand.failed_criteria_ids) == 12
    store.close()


def test_explicit_ticker_universe_override(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    # No catalysts seeded; the explicit list drives the universe.
    report = discover_binary_trades(store, today=TODAY, tickers=["aaa", "bbb"], persist=False)
    assert {c.ticker for c in report.candidates} == {"AAA", "BBB"}
    store.close()


def test_persist_writes_scorecard_runs(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_catalyst(store, "AAA", day=date(2026, 6, 1))

    report = discover_binary_trades(store, today=TODAY, persist=True)
    cand = report.candidates[0]
    run = get_scorecard_run(store, cand.scorecard_run_id)
    assert run is not None
    assert run.ticker == "AAA"
    store.close()


def test_ranking_qualifying_first(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_catalyst(store, "AAA", day=date(2026, 6, 1))
    _seed_catalyst(store, "BBB", day=date(2026, 6, 1))

    report = discover_binary_trades(store, today=TODAY, min_criteria_passed=6, persist=False)
    # Candidates are sorted qualifying-first, then by criteria passed desc.
    quals = [c.qualifies for c in report.candidates]
    assert quals == sorted(quals, reverse=True)
    store.close()


def test_render_empty_and_populated(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_catalyst(store, "AAA", day=date(2026, 6, 1))

    empty = discover_binary_trades(store, today=TODAY, min_criteria_passed=13, persist=False)
    md_empty = render_discovery_report(empty)
    assert "No net-new binary trades cleared the bar" in md_empty
    assert md_empty.endswith("\n")

    populated = discover_binary_trades(store, today=TODAY, min_criteria_passed=0, persist=False)
    md = render_discovery_report(populated)
    assert "Discovery — net-new binary trades (0/12)" in md
    assert "AAA" in md
    store.close()
