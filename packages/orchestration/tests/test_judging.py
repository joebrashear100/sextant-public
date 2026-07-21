"""Tests for building the analyst overlay from the LLM judge (FF-0146)."""

from __future__ import annotations

from datetime import UTC, datetime

from finforge_agents._llm import FixtureLLMClient
from finforge_agents.judge import JudgmentAnalyst
from finforge_core.models.agents import AgentResult
from finforge_core.models.state import TradingStateSnapshot
from finforge_orchestration.judging import build_overlay_from_judgments
from finforge_store.db import EvidenceStore

TODAY = datetime(2026, 6, 30, 12, tzinfo=UTC)


def test_build_overlay_and_persist_provenance(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = EvidenceStore(tmp_path / "evidence.db")
    overlay = build_overlay_from_judgments(
        store, ["MNKD"], today=TODAY, analyst=JudgmentAnalyst(llm=FixtureLLMClient())
    )
    # The qualitative fields are present; mechanical fields are NOT injected.
    assert overlay["MNKD"]["p_favorable"] == 0.9
    assert overlay["MNKD"]["structural_floor_pct"] == 0.45
    assert overlay["MNKD"]["mispricing_source"] == "unrelated"
    assert "catalyst_days_out" not in overlay["MNKD"]
    assert "avg_dollar_volume" not in overlay["MNKD"]
    # The judgment is persisted as an agent_run for provenance.
    n = store.conn.execute(
        "SELECT COUNT(*) AS c FROM agent_runs WHERE agent_name = 'judge'"
    ).fetchone()["c"]
    assert n == 1
    store.close()


def test_overlay_carries_judge_upside(tmp_path) -> None:  # type: ignore[no-untyped-def]
    # The judge can now supply the upside leg; build_overlay must pass it through
    # (OVERLAY_FIELDS wiring) so pipeline-priced names get a non-null EV.
    store = EvidenceStore(tmp_path / "evidence.db")

    class _UpsideStub:
        def run(self, state: TradingStateSnapshot) -> AgentResult:
            return AgentResult(
                agent_run_id=f"stub-{state.ticker}",
                agent_name="judge",
                ticker=state.ticker,
                output={
                    "p_favorable": 0.7,
                    "structural_floor_pct": 0.40,
                    "upside_to_target_pct": 1.20,
                },
            )

    overlay = build_overlay_from_judgments(
        store, ["ZZZ"], today=TODAY, analyst=_UpsideStub()  # type: ignore[arg-type]
    )
    assert overlay["ZZZ"]["upside_to_target_pct"] == 1.20
    assert overlay["ZZZ"]["structural_floor_pct"] == 0.40
    store.close()


def test_judge_failure_degrades_to_mechanical(tmp_path) -> None:  # type: ignore[no-untyped-def]
    # A judge error (e.g. a 401 from a missing/expired token) must not abort the
    # cycle; the ticker degrades to mechanical scoring (no overlay entry).
    store = EvidenceStore(tmp_path / "evidence.db")

    class _BoomAnalyst:
        def run(self, state: TradingStateSnapshot) -> AgentResult:
            raise RuntimeError("claude -p reported an error (api_error_status=401)")

    overlay = build_overlay_from_judgments(
        store, ["AAA", "BBB"], today=TODAY, analyst=_BoomAnalyst()  # type: ignore[arg-type]
    )
    assert overlay == {}  # both degraded; nothing propagated
    n = store.conn.execute("SELECT COUNT(*) AS c FROM agent_runs").fetchone()["c"]
    assert n == 0  # failed judgments write no provenance
    store.close()


class _StubAnalyst:
    """Duck-typed JudgmentAnalyst that records which tickers it judged."""

    def __init__(self) -> None:
        self.ran: list[str] = []

    def run(self, state: TradingStateSnapshot) -> AgentResult:
        self.ran.append(state.ticker)
        return AgentResult(
            agent_run_id=f"stub-{state.ticker}",
            agent_name="judge",
            ticker=state.ticker,
            output={"p_favorable": 0.7},
        )


def test_judge_ticker_cap_drops_overflow(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("FINFORGE_JUDGE_MAX_TICKERS", "2")
    store = EvidenceStore(tmp_path / "evidence.db")
    stub = _StubAnalyst()
    overlay = build_overlay_from_judgments(
        store,
        ["AAA", "BBB", "CCC"],
        today=TODAY,
        analyst=stub,  # type: ignore[arg-type]
    )
    assert stub.ran == ["AAA", "BBB"]  # first N in caller order; overflow never judged
    assert set(overlay) == {"AAA", "BBB"}
    n = store.conn.execute("SELECT COUNT(*) AS c FROM agent_runs").fetchone()["c"]
    assert n == 2  # dropped tickers leave no provenance rows
    store.close()


def test_judge_ticker_cap_defaults_to_twelve(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.delenv("FINFORGE_JUDGE_MAX_TICKERS", raising=False)
    store = EvidenceStore(tmp_path / "evidence.db")
    stub = _StubAnalyst()
    tickers = [f"T{i:02d}" for i in range(15)]
    overlay = build_overlay_from_judgments(store, tickers, today=TODAY, analyst=stub)  # type: ignore[arg-type]
    assert len(stub.ran) == 12
    assert len(overlay) == 12
    store.close()


def test_judge_ticker_cap_invalid_value_falls_back(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("FINFORGE_JUDGE_MAX_TICKERS", "banana")
    store = EvidenceStore(tmp_path / "evidence.db")
    stub = _StubAnalyst()
    overlay = build_overlay_from_judgments(store, ["AAA", "BBB"], today=TODAY, analyst=stub)  # type: ignore[arg-type]
    assert len(overlay) == 2  # unparseable cap falls back to the default (12)
    monkeypatch.setenv("FINFORGE_JUDGE_MAX_TICKERS", "0")
    overlay = build_overlay_from_judgments(store, ["CCC"], today=TODAY, analyst=stub)  # type: ignore[arg-type]
    assert len(overlay) == 1  # non-positive cap also falls back
    store.close()
