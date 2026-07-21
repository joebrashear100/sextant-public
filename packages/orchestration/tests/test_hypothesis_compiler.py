"""The hypothesis compiler: routing + validation of executability."""

from __future__ import annotations

import pytest
from finforge_core.enums import CatalystType, EdgeSource
from finforge_core.models.hypothesis import Hypothesis
from finforge_orchestration.hypothesis_compiler import (
    HypothesisCompileError,
    compile_hypothesis,
)


def _gated(**overrides) -> Hypothesis:  # type: ignore[no-untyped-def]
    base = {
        "name": "merger arb",
        "thesis": "spread too wide",
        "edge_source": EdgeSource.CATALYST_BASE_RATE,
        "catalyst_gated": True,
        "catalyst_types": (CatalystType.MERGER_CLOSE,),
    }
    base.update(overrides)
    return Hypothesis(**base)  # type: ignore[arg-type]


def test_gated_hypothesis_routes_to_catalyst_discovery() -> None:
    compiled = compile_hypothesis(_gated())
    assert compiled.route == "catalyst_discovery"
    assert compiled.catalyst_types == (CatalystType.MERGER_CLOSE,)
    assert compiled.hypothesis_id == _gated().hypothesis_id
    assert "catalyst_gated" in compiled.structure_features


def test_mechanical_hypothesis_routes_to_lab() -> None:
    h = Hypothesis(
        name="reversion",
        thesis="oversold reverts",
        edge_source=EdgeSource.TECHNICAL_REVERSION,
        catalyst_gated=False,
    )
    compiled = compile_hypothesis(h)
    assert compiled.route == "mechanical_lab"
    assert compiled.catalyst_types == ()


def test_inverted_hold_window_rejected() -> None:
    with pytest.raises(HypothesisCompileError, match="hold window inverted"):
        compile_hypothesis(_gated(hold_days_min=100, hold_days_max=30))


def test_gated_without_catalyst_types_rejected() -> None:
    # Bypass the model's own default by building gated then clearing types is not
    # possible (frozen); instead a gated hypothesis with empty types is the target.
    h = Hypothesis(
        name="bad gated",
        thesis="x",
        edge_source=EdgeSource.CATALYST_BASE_RATE,
        catalyst_gated=True,
        catalyst_types=(),
    )
    with pytest.raises(HypothesisCompileError, match="names no catalyst types"):
        compile_hypothesis(h)


def test_mechanical_with_catalyst_types_rejected() -> None:
    h = Hypothesis(
        name="confused",
        thesis="x",
        edge_source=EdgeSource.TECHNICAL_REVERSION,
        catalyst_gated=False,
        catalyst_types=(CatalystType.PDUFA,),
    )
    with pytest.raises(HypothesisCompileError, match="must not name catalyst types"):
        compile_hypothesis(h)


def test_mechanical_requiring_floor_rejected() -> None:
    h = Hypothesis(
        name="floorless",
        thesis="x",
        edge_source=EdgeSource.TECHNICAL_REVERSION,
        catalyst_gated=False,
        require_structural_floor=True,
    )
    with pytest.raises(HypothesisCompileError, match="cannot require a structural floor"):
        compile_hypothesis(h)


def _options_positioning(**overrides) -> Hypothesis:  # type: ignore[no-untyped-def]
    base = {
        "name": "iv spike",
        "thesis": "informed options flow leads the underlying",
        "edge_source": EdgeSource.OPTIONS_POSITIONING,
        "catalyst_gated": False,
        "require_iv_rank_extreme": True,
    }
    base.update(overrides)
    return Hypothesis(**base)  # type: ignore[arg-type]


def test_options_positioning_routes_to_options_positioning() -> None:
    compiled = compile_hypothesis(_options_positioning())
    assert compiled.route == "options_positioning"
    assert compiled.require_iv_rank_extreme is True
    assert compiled.require_unusual_options_volume is False
    assert "iv_rank_gated" in compiled.structure_features


def test_options_positioning_catalyst_gated_rejected() -> None:
    h = Hypothesis(
        name="confused",
        thesis="x",
        edge_source=EdgeSource.OPTIONS_POSITIONING,
        catalyst_gated=True,
        catalyst_types=(CatalystType.MERGER_CLOSE,),
        require_iv_rank_extreme=True,
    )
    with pytest.raises(HypothesisCompileError, match="cannot be catalyst-gated"):
        compile_hypothesis(h)


def test_options_positioning_gate_on_wrong_edge_source_rejected() -> None:
    h = Hypothesis(
        name="mismatched gate",
        thesis="x",
        edge_source=EdgeSource.TECHNICAL_REVERSION,
        catalyst_gated=False,
        require_iv_rank_extreme=True,
    )
    with pytest.raises(HypothesisCompileError, match="requires edge_source=options_positioning"):
        compile_hypothesis(h)
