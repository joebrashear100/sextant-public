"""Protocols defining the contracts every package implements.

Each Protocol here is the *only* surface a downstream consumer should depend on.
Concrete implementations live in `providers/`, `store/`, `scorer/`, `agents/`.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

from finforge_core.models.actions import WriteResult
from finforge_core.models.agents import AgentResult
from finforge_core.models.facts import Fact
from finforge_core.models.scoring import CriterionScore
from finforge_core.models.state import TradingStateSnapshot


@runtime_checkable
class Provider(Protocol):
    """Adapter for one external data source.

    ``Sequence[Fact]`` (not ``list``) so concrete implementations may return
    a narrower list type — e.g. ``list[Quote]`` — without violating variance.
    """

    name: str

    def fetch(self, ticker: str) -> Sequence[Fact]:
        """Fetch all available facts for a ticker. Idempotent."""
        ...


@runtime_checkable
class Writer(Protocol):
    """Persists a Fact to the evidence store."""

    def write(self, fact: Fact) -> WriteResult: ...


@runtime_checkable
class Scorer(Protocol):
    """Scores ONE criterion against a state snapshot."""

    criterion_id: int
    criterion_name: str
    rubric_version: str

    def score(self, state: TradingStateSnapshot) -> CriterionScore: ...


@runtime_checkable
class Agent(Protocol):
    """A LangGraph-style node. Pure function over state."""

    name: str

    def run(self, state: TradingStateSnapshot) -> AgentResult: ...
