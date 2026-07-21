"""Verify Protocols structurally accept correct implementations."""

from __future__ import annotations

import uuid

from finforge_core.models.actions import WriteResult
from finforge_core.models.agents import AgentResult
from finforge_core.models.facts import Fact
from finforge_core.models.scoring import CriterionScore
from finforge_core.models.state import TradingStateSnapshot
from finforge_core.protocols import Agent, Provider, Scorer, Writer


class _FakeProvider:
    name = "fake"

    def fetch(self, ticker: str) -> list[Fact]:
        return []


class _FakeWriter:
    def write(self, fact: Fact) -> WriteResult:
        return WriteResult(outcome="written", fact_id="x")


class _FakeScorer:
    criterion_id = 1
    criterion_name = "fake"
    rubric_version = "v1"

    def score(self, state: TradingStateSnapshot) -> CriterionScore:
        return CriterionScore(
            criterion_id=1,
            criterion_name="fake",
            score=0.5,
            confidence=0.5,
            evidence_fact_ids=[],
            rubric_version="v1",
            rationale="r",
        )


class _FakeAgent:
    name = "fake"

    def run(self, state: TradingStateSnapshot) -> AgentResult:
        return AgentResult(agent_run_id=str(uuid.uuid4()), agent_name="fake")


def test_provider_protocol() -> None:
    p: Provider = _FakeProvider()
    assert isinstance(p, Provider)
    assert p.fetch("X") == []


def test_writer_protocol() -> None:
    w: Writer = _FakeWriter()
    assert isinstance(w, Writer)


def test_scorer_protocol() -> None:
    s: Scorer = _FakeScorer()
    assert isinstance(s, Scorer)


def test_agent_protocol() -> None:
    a: Agent = _FakeAgent()
    assert isinstance(a, Agent)
