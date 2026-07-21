"""The hypothesis proposer (Level 2): fixture replay, coercion, dedupe, fail-soft."""

from __future__ import annotations

from typing import Any

from finforge_agents._llm import FixtureLLMClient
from finforge_agents.hypothesis_proposer import (
    HypothesisProposalBatch,
    HypothesisProposer,
)
from finforge_core.enums import EdgeSource, HypothesisOrigin
from finforge_core.models.hypothesis import Hypothesis


def test_proposer_returns_typed_hypotheses_from_fixture() -> None:
    hypotheses, result = HypothesisProposer(llm=FixtureLLMClient()).propose(n=8)
    assert result.agent_name == "hypothesis_proposer"
    assert all(isinstance(h, Hypothesis) for h in hypotheses)
    assert all(h.origin is HypothesisOrigin.LLM for h in hypotheses)
    # The fixture carries 5 distinct structures.
    assert len(hypotheses) == 5
    names = {h.name for h in hypotheses}
    assert "Structural-floor merger arb" in names


def test_proposer_fixture_includes_options_positioning_structure() -> None:
    """The live LLM wire schema must round-trip the ADR-0034 gates, not just the model."""
    hypotheses, _ = HypothesisProposer(llm=FixtureLLMClient()).propose(n=8)
    opt = next(h for h in hypotheses if h.edge_source is EdgeSource.OPTIONS_POSITIONING)
    assert opt.catalyst_gated is False
    assert opt.require_iv_rank_extreme is True
    assert opt.require_unusual_options_volume is True
    assert "iv_rank_gated" in opt.structure_features
    assert "unusual_volume_gated" in opt.structure_features


def test_proposer_respects_n_cap() -> None:
    hypotheses, _ = HypothesisProposer(llm=FixtureLLMClient()).propose(n=2)
    assert len(hypotheses) == 2


def test_proposer_stamps_generation() -> None:
    hypotheses, _ = HypothesisProposer(llm=FixtureLLMClient()).propose(generation=3)
    assert all(h.generation == 3 for h in hypotheses)


class _StubLLM:
    """Returns a hand-built batch so coercion/dedupe branches are exercised directly."""

    name = "stub"

    def __init__(self, batch: HypothesisProposalBatch) -> None:
        self._batch = batch

    def complete_typed(self, **_: Any) -> tuple[Any, dict[str, Any]]:
        return self._batch, {"input_tokens": 1, "output_tokens": 1, "model": "stub"}


def test_proposer_drops_bad_enum_and_dedupes(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    batch = HypothesisProposalBatch.model_validate(
        {
            "proposals": [
                {  # valid
                    "name": "good",
                    "thesis": "t",
                    "edge_source": "structural_floor",
                    "catalyst_gated": True,
                    "catalyst_types": ["merger_close"],
                },
                {  # duplicate STRUCTURE of the first (different name) => deduped
                    "name": "dupe",
                    "thesis": "t2",
                    "edge_source": "structural_floor",
                    "catalyst_gated": True,
                    "catalyst_types": ["merger_close"],
                },
                {  # invalid edge_source => dropped fail-soft
                    "name": "bad-edge",
                    "thesis": "t3",
                    "edge_source": "not_a_real_edge",
                    "catalyst_gated": False,
                    "catalyst_types": [],
                },
            ]
        }
    )
    hypotheses, _ = HypothesisProposer(llm=_StubLLM(batch)).propose(n=8)
    assert len(hypotheses) == 1
    assert hypotheses[0].name == "good"
    assert hypotheses[0].edge_source is EdgeSource.STRUCTURAL_FLOOR


def test_proposer_renders_learned_weights_into_prompt() -> None:
    # With learned weights present the user message should surface them so the
    # model can steer; this guards the exploit-vs-explore prompt branch.
    proposer = HypothesisProposer(llm=FixtureLLMClient())
    msg = proposer._render_user_message({"edge:insider_cluster": 0.82}, n=5)
    assert "edge:insider_cluster" in msg
    assert "0.82" in msg
    empty = proposer._render_user_message({}, n=5)
    assert "No structure edge learned yet" in empty
