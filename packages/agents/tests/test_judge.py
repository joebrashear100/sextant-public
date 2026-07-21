"""Tests for the JudgmentAnalyst (fixture-replay) — FF-0146."""

from __future__ import annotations

from datetime import UTC, date, datetime

from finforge_agents._llm import FixtureLLMClient
from finforge_agents.judge import AsymmetricJudgment, JudgmentAnalyst
from finforge_core.enums import CatalystType
from finforge_core.models.facts import Catalyst, FundamentalMetric
from finforge_core.models.state import TradingStateSnapshot

TODAY = datetime(2026, 6, 30, 12, tzinfo=UTC)


def test_judge_produces_typed_judgment_from_fixture() -> None:
    analyst = JudgmentAnalyst(llm=FixtureLLMClient())
    snap = TradingStateSnapshot(snapshot_id="s", ticker="MNKD", as_of=TODAY, facts=[])
    result = analyst.run(snap)
    assert result.agent_name == "judge"
    assert result.ticker == "MNKD"
    assert result.output["p_favorable"] == 0.9
    assert result.output["mispricing_source"] == "unrelated"
    assert result.output["has_primary_evidence"] is True
    assert result.output["p_basis"]  # a recorded basis is present


def test_judgment_schema_defaults_are_conservative() -> None:
    j = AsymmetricJudgment(ticker="X", p_favorable=0.5, p_basis="base rate")
    assert j.structural_floor_pct is None
    assert j.mispricing_source == "none"
    assert j.has_primary_evidence is False


def _snapshot_with_evidence() -> TradingStateSnapshot:
    catalyst = Catalyst(
        ticker="MNKD",
        source="biotech_events:curated",
        fetched_at=TODAY,
        observed_at=TODAY,
        catalyst_type=CatalystType.PDUFA,
        expected_date=date(2026, 7, 26),
        binary=True,
        notes="FUROSCIX ReadyFlow Autoinjector: edema in CHF/CKD",
    )
    metric = FundamentalMetric(
        ticker="MNKD",
        source="fundamentals:cash",
        fetched_at=TODAY,
        observed_at=datetime(2026, 6, 1, 12, tzinfo=UTC),
        metric_name="cash",
        metric_value=133861000.0,
        period="2026Q1",
    )
    return TradingStateSnapshot(
        snapshot_id="s", ticker="MNKD", as_of=TODAY, facts=[metric, catalyst]
    )


def test_render_user_message_carries_fact_content_and_ids() -> None:
    """The judge must SEE the evidence — payloads and citable ids, not just metadata.

    Regression guard for the blindfolded-judge bug: the renderer emitted only
    `kind | source | observed` lines, so every live judgment abstained at p=0.5
    and `cited_fact_ids` could never reference a real fact.
    """
    snap = _snapshot_with_evidence()
    analyst = JudgmentAnalyst(llm=FixtureLLMClient())
    msg = analyst._render_user_message(snap)
    # Substantive payload content is present, not just envelope metadata.
    assert "pdufa" in msg
    assert "2026-07-26" in msg
    assert "FUROSCIX" in msg
    assert "133861000" in msg
    # Real, citable fact ids (content_hash prefixes) are rendered.
    for fact in snap.facts:
        assert fact.content_hash[:16] in msg


def test_render_user_message_puts_catalysts_first_and_caps() -> None:
    snap = _snapshot_with_evidence()
    analyst = JudgmentAnalyst(llm=FixtureLLMClient())
    msg = analyst._render_user_message(snap)
    lines = [ln for ln in msg.splitlines() if " | " in ln and not ln.startswith("Facts (")]
    assert "catalyst" in lines[0]  # catalyst outranks the (newer) fundamental
    # Overflow beyond the render cap is disclosed, never silently dropped.
    many = TradingStateSnapshot(
        snapshot_id="s",
        ticker="MNKD",
        as_of=TODAY,
        facts=[
            FundamentalMetric(
                ticker="MNKD",
                source=f"fundamentals:m{i}",
                fetched_at=TODAY,
                observed_at=TODAY,
                metric_name=f"m{i}",
                metric_value=i,
                period="2026Q1",
            )
            for i in range(120)
        ],
    )
    capped = analyst._render_user_message(many)
    assert "(+40 older fact(s) omitted)" in capped
