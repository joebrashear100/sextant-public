"""Fundamentals analyst — fixture-replay tests."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from finforge_agents.analysts.fundamentals import (
    AGENT_NAME,
    PROMPT_VERSION,
    FundamentalsAnalyst,
    FundamentalsOutput,
)
from finforge_core.enums import CatalystType
from finforge_core.models.facts import Catalyst, Filing, Quote
from finforge_core.models.state import TradingStateSnapshot
from finforge_core.protocols import Agent


@pytest.fixture
def state_with_catalyst_and_filing() -> TradingStateSnapshot:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    return TradingStateSnapshot(
        snapshot_id="snap-1",
        ticker="MNKD",
        as_of=today,
        facts=[
            Quote(
                ticker="MNKD",
                source="finnhub:quote",
                fetched_at=today,
                observed_at=today,
                price=Decimal("5.25"),
            ),
            Catalyst(
                ticker="MNKD",
                source="biopharmcatalyst:scrape",
                fetched_at=today,
                observed_at=today,
                catalyst_type=CatalystType.PDUFA,
                expected_date=date(2026, 5, 29),
                binary=True,
                notes="Tyvaso DPI sNDA",
            ),
            Filing(
                ticker="MNKD",
                source="sec:edgar",
                fetched_at=today,
                observed_at=today - timedelta(days=10),
                form_type="8-K",
                accession_number="0001213900-26-000040",
                filed_at=today - timedelta(days=10),
                item_codes=["Item 8.01"],
                summary="sNDA acceptance",
            ),
        ],
        correlation_id="corr-test",
    )


def test_agent_protocol_compliance() -> None:
    a: Agent = FundamentalsAnalyst()
    assert a.name == AGENT_NAME


def test_run_produces_typed_output(
    state_with_catalyst_and_filing: TradingStateSnapshot,
) -> None:
    a = FundamentalsAnalyst()
    result = a.run(state_with_catalyst_and_filing)
    assert result.agent_name == "fundamentals"
    assert result.ticker == "MNKD"
    assert result.prompt_version == PROMPT_VERSION
    output = FundamentalsOutput.model_validate(result.output)
    assert output.ticker == "MNKD"
    assert 0.0 <= output.thesis_strength <= 1.0
    assert "PDUFA" in output.catalyst_summary or "Tyvaso" in output.catalyst_summary


def test_run_records_evidence(
    state_with_catalyst_and_filing: TradingStateSnapshot,
) -> None:
    a = FundamentalsAnalyst()
    result = a.run(state_with_catalyst_and_filing)
    # 1 catalyst + 1 filing = 2 evidence entries
    assert len(result.evidence_fact_ids) == 2


def test_run_propagates_correlation_id(
    state_with_catalyst_and_filing: TradingStateSnapshot,
) -> None:
    a = FundamentalsAnalyst()
    result = a.run(state_with_catalyst_and_filing)
    assert result.correlation_id == "corr-test"


def test_run_records_token_usage(
    state_with_catalyst_and_filing: TradingStateSnapshot,
) -> None:
    a = FundamentalsAnalyst()
    result = a.run(state_with_catalyst_and_filing)
    assert result.input_tokens == 540
    assert result.output_tokens == 180
    assert result.model_name == "claude-haiku-4-5-fixture"


def test_run_unknown_ticker_raises() -> None:
    today = datetime(2026, 5, 15, 12, tzinfo=UTC)
    state = TradingStateSnapshot(
        snapshot_id="s",
        ticker="UNKNOWN_TICKER",
        as_of=today,
        facts=[],
    )
    a = FundamentalsAnalyst()
    with pytest.raises(FileNotFoundError):
        a.run(state)
