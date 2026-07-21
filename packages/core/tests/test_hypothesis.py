"""The Hypothesis atom: structural identity, feature decomposition, immutability."""

from __future__ import annotations

import pytest
from finforge_core.enums import CatalystType, EdgeSource, HypothesisOrigin
from finforge_core.models.hypothesis import Hypothesis
from pydantic import ValidationError


def _merger(**overrides) -> Hypothesis:  # type: ignore[no-untyped-def]
    base = {
        "name": "Structural-floor merger arb",
        "thesis": "Signed cash deals are mispriced when antitrust fear widens the spread.",
        "edge_source": EdgeSource.STRUCTURAL_FLOOR,
        "catalyst_gated": True,
        "catalyst_types": (CatalystType.MERGER_CLOSE, CatalystType.TENDER_OFFER),
        "require_structural_floor": True,
    }
    base.update(overrides)
    return Hypothesis(**base)  # type: ignore[arg-type]


def test_id_is_stable_and_ignores_description_and_provenance() -> None:
    a = _merger()
    # Same structure, different name/thesis/provenance => SAME id (dedupe works).
    b = _merger(
        name="totally different label",
        thesis="a different story entirely",
        origin=HypothesisOrigin.LLM,
        generation=4,
        parent_id="deadbeef",
    )
    assert a.hypothesis_id == b.hypothesis_id
    assert len(a.hypothesis_id) == 16


def test_id_ignores_catalyst_type_ordering() -> None:
    a = _merger(catalyst_types=(CatalystType.MERGER_CLOSE, CatalystType.TENDER_OFFER))
    b = _merger(catalyst_types=(CatalystType.TENDER_OFFER, CatalystType.MERGER_CLOSE))
    assert a.hypothesis_id == b.hypothesis_id


def test_id_changes_when_structure_changes() -> None:
    base = _merger()
    assert base.hypothesis_id != _merger(require_structural_floor=False).hypothesis_id
    assert base.hypothesis_id != _merger(hold_days_max=90).hypothesis_id
    assert base.hypothesis_id != _merger(edge_source=EdgeSource.INSIDER_CLUSTER).hypothesis_id


def _options_positioning(**overrides) -> Hypothesis:  # type: ignore[no-untyped-def]
    base = {
        "name": "Elevated-IV unusual-volume equity follow",
        "thesis": "Informed options positioning leads a move in the underlying.",
        "edge_source": EdgeSource.OPTIONS_POSITIONING,
        "catalyst_gated": False,
        "require_iv_rank_extreme": True,
        "require_unusual_options_volume": True,
    }
    base.update(overrides)
    return Hypothesis(**base)  # type: ignore[arg-type]


def test_options_positioning_id_changes_when_gates_change() -> None:
    base = _options_positioning()
    assert base.hypothesis_id != _options_positioning(require_iv_rank_extreme=False).hypothesis_id
    assert (
        base.hypothesis_id
        != _options_positioning(require_unusual_options_volume=False).hypothesis_id
    )


def test_structure_features_for_options_positioning_hypothesis() -> None:
    feats = set(_options_positioning().structure_features)
    assert "iv_rank_gated" in feats
    assert "unusual_volume_gated" in feats
    assert "edge:options_positioning" in feats
    assert "mechanical" in feats  # not catalyst-gated, same tag mechanical_lab carries
    assert not any(f.startswith("catalyst:") for f in feats)


def test_structure_features_omit_options_positioning_gates_when_off() -> None:
    h = _options_positioning(require_iv_rank_extreme=False, require_unusual_options_volume=False)
    feats = set(h.structure_features)
    assert "iv_rank_gated" not in feats
    assert "unusual_volume_gated" not in feats


def test_structure_features_for_gated_hypothesis() -> None:
    feats = set(_merger().structure_features)
    assert "catalyst_gated" in feats
    assert "floor_gated" in feats
    assert "edge:structural_floor" in feats
    assert "catalyst:merger_close" in feats
    assert "catalyst:tender_offer" in feats
    assert "mechanical" not in feats
    assert "insider_confirmed" not in feats  # gate is off


def test_structure_features_for_mechanical_hypothesis() -> None:
    h = Hypothesis(
        name="Mechanical reversion",
        thesis="Oversold quality names revert.",
        edge_source=EdgeSource.TECHNICAL_REVERSION,
        catalyst_gated=False,
    )
    feats = set(h.structure_features)
    assert "mechanical" in feats
    assert "edge:technical_reversion" in feats
    assert not any(f.startswith("catalyst:") for f in feats)
    assert "catalyst_gated" not in feats


def test_features_are_sorted_and_deterministic() -> None:
    feats = _merger().structure_features
    assert list(feats) == sorted(feats)
    assert feats == _merger().structure_features


def test_frozen_and_extra_forbidden() -> None:
    h = _merger()
    with pytest.raises(ValidationError):
        h.name = "mutated"  # type: ignore[misc]
    with pytest.raises(ValidationError):
        Hypothesis(
            name="x",
            thesis="y",
            edge_source=EdgeSource.STRUCTURAL_FLOOR,
            catalyst_gated=False,
            bogus_field=1,  # type: ignore[call-arg]
        )
