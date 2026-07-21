"""Writer + idempotency + cross-check + scorecard + recommendation tests."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from finforge_core.cross_check import cross_check
from finforge_core.enums import Recommendation as RecommendationDecision
from finforge_core.models.facts import Quote
from finforge_core.models.scoring import CriterionScore, Recommendation, ScorecardRun
from finforge_store.db import EvidenceStore
from finforge_store.queries.facts import find_facts_by_ticker, get_fact
from finforge_store.queries.scoring import get_scorecard_run
from finforge_store.writers.cross_checks import write_cross_check
from finforge_store.writers.facts import write_fact
from finforge_store.writers.recommendations import write_recommendation
from finforge_store.writers.scoring import write_scorecard_run


def test_write_fact_basic(store: EvidenceStore, quote_finnhub: Quote) -> None:
    result = write_fact(store, quote_finnhub)
    assert result.outcome == "written"
    assert result.fact_id == quote_finnhub.content_hash


def test_write_fact_idempotent(store: EvidenceStore, quote_finnhub: Quote) -> None:
    a = write_fact(store, quote_finnhub)
    b = write_fact(store, quote_finnhub)
    assert a.outcome == "written"
    assert b.outcome == "skipped_duplicate"
    assert a.fact_id == b.fact_id


def test_round_trip_fact(store: EvidenceStore, quote_finnhub: Quote) -> None:
    write_fact(store, quote_finnhub)
    rebuilt = get_fact(store, quote_finnhub.content_hash)
    assert rebuilt is not None
    assert rebuilt.ticker == quote_finnhub.ticker
    assert rebuilt.price == quote_finnhub.price


def test_find_facts_by_ticker(
    store: EvidenceStore, quote_finnhub: Quote, quote_yfinance: Quote
) -> None:
    write_fact(store, quote_finnhub)
    write_fact(store, quote_yfinance)
    results = find_facts_by_ticker(store, "MNKD")
    sources = {f.source for f in results}
    assert sources == {"finnhub:quote", "yfinance:quote"}


def test_cross_check_writes_row(
    store: EvidenceStore, quote_finnhub: Quote, quote_yfinance: Quote
) -> None:
    write_fact(store, quote_finnhub)
    write_fact(store, quote_yfinance)
    cc = cross_check(
        quote_finnhub,
        quote_yfinance,
        metric_name="price",
        primary_value=quote_finnhub.price,
        secondary_value=quote_yfinance.price,
    )
    write_cross_check(store, cc)
    rows = store.conn.execute("SELECT * FROM cross_checks").fetchall()
    assert len(rows) == 1
    assert rows[0]["metric_name"] == "price"


def test_scorecard_round_trip(store: EvidenceStore) -> None:
    sr_id = str(uuid.uuid4())
    run = ScorecardRun(
        scorecard_run_id=sr_id,
        ticker="MNKD",
        criterion_scores=[
            CriterionScore(
                criterion_id=8,
                criterion_name="catalyst_rich",
                score=1.0,
                confidence=1.0,
                evidence_fact_ids=[],
                rubric_version="v1",
                rationale="3 catalysts in next 90 days",
            )
        ],
        aggregate_score=1.0,
    )
    write_scorecard_run(store, run)
    got = get_scorecard_run(store, sr_id)
    assert got is not None
    assert got.criterion_scores[0].criterion_id == 8
    assert got.aggregate_score == 1.0


def test_recommendation_round_trip(store: EvidenceStore) -> None:
    sr_id = str(uuid.uuid4())
    write_scorecard_run(
        store,
        ScorecardRun(
            scorecard_run_id=sr_id,
            ticker="MNKD",
            criterion_scores=[
                CriterionScore(
                    criterion_id=1,
                    criterion_name="x",
                    score=0.5,
                    confidence=0.5,
                    evidence_fact_ids=[],
                    rubric_version="v1",
                    rationale="r",
                )
            ],
            aggregate_score=0.5,
        ),
    )
    rec_id = str(uuid.uuid4())
    rec = Recommendation(
        recommendation_id=rec_id,
        ticker="MNKD",
        decision=RecommendationDecision.HOLD,
        rationale="catalyst-rich; await PDUFA",
        scorecard_run_id=sr_id,
        confidence=0.7,
        cost_usd=Decimal("0.012"),
        issued_at=datetime(2026, 5, 15, 12, 0, 0, tzinfo=UTC),
    )
    write_recommendation(store, rec)
    rows = store.conn.execute(
        "SELECT * FROM recommendations WHERE recommendation_id = ?", (rec_id,)
    ).fetchall()
    assert len(rows) == 1
    assert rows[0]["ticker"] == "MNKD"
