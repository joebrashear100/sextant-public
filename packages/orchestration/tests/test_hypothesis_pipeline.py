"""The generate -> compile -> persist pipeline (fixture proposer + real store)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from finforge_agents._llm import FixtureLLMClient
from finforge_agents.hypothesis_proposer import (
    HypothesisProposalBatch,
    HypothesisProposer,
)
from finforge_orchestration.hypothesis_pipeline import generate_hypotheses
from finforge_store.db import EvidenceStore
from finforge_store.queries.hypotheses import all_hypotheses

NOW = datetime(2026, 7, 1, 10, 0, tzinfo=UTC)


def _store(tmp_path) -> EvidenceStore:  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def test_pipeline_persists_compiled_hypotheses(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    proposer = HypothesisProposer(llm=FixtureLLMClient())
    report = generate_hypotheses(store, proposer, now=NOW, n=8)

    assert report.proposed == 5
    assert len(report.persisted) == 5
    assert report.compile_errors == []
    routes = {p.route for p in report.persisted}
    assert routes == {"catalyst_discovery", "mechanical_lab", "options_positioning"}
    assert len(all_hypotheses(store)) == 5
    store.close()


def test_pipeline_is_idempotent_on_rerun(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    proposer = HypothesisProposer(llm=FixtureLLMClient())
    generate_hypotheses(store, proposer, now=NOW, n=8)
    generate_hypotheses(store, proposer, now=NOW, n=8)
    # Same structures re-proposed => upserted in place, population unchanged.
    assert len(all_hypotheses(store)) == 5
    store.close()


class _StubLLM:
    name = "stub"

    def __init__(self, batch: HypothesisProposalBatch) -> None:
        self._batch = batch

    def complete_typed(self, **_: Any) -> tuple[Any, dict[str, Any]]:
        return self._batch, {"input_tokens": 1, "output_tokens": 1, "model": "stub"}


def test_pipeline_records_compile_errors_without_persisting(tmp_path) -> None:  # type: ignore[no-untyped-def]
    # A gated proposal with no catalyst types coerces to a valid Hypothesis but
    # cannot compile — it must land in compile_errors, not the hypotheses table.
    store = _store(tmp_path)
    batch = HypothesisProposalBatch.model_validate(
        {
            "proposals": [
                {
                    "name": "uncompilable",
                    "thesis": "gated but no catalysts",
                    "edge_source": "catalyst_base_rate",
                    "catalyst_gated": True,
                    "catalyst_types": [],
                }
            ]
        }
    )
    report = generate_hypotheses(store, HypothesisProposer(llm=_StubLLM(batch)), now=NOW)
    assert report.persisted == []
    assert len(report.compile_errors) == 1
    assert "uncompilable" in report.compile_errors[0]
    assert all_hypotheses(store) == []
    store.close()
