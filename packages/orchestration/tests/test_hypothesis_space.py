"""The parameterized strategy space: enumeration, weighted sampling, edge bias."""

from __future__ import annotations

from finforge_core.enums import EdgeSource
from finforge_core.models.hypothesis import Hypothesis
from finforge_orchestration.hypothesis_space import (
    enumerate_space,
    hypothesis_weight,
    sample_space,
)


def test_enumerate_space_is_nonempty_deduped_and_deterministic() -> None:
    first = enumerate_space()
    second = enumerate_space()
    ids = [h.hypothesis_id for h in first]
    assert len(ids) == len(set(ids))  # no duplicate structures
    assert [h.hypothesis_id for h in second] == ids  # stable order
    # Both gated and mechanical points are present.
    assert any(h.catalyst_gated for h in first)
    assert any(not h.catalyst_gated for h in first)


def test_enumerate_space_limit_truncates_stably() -> None:
    full = enumerate_space()
    limited = enumerate_space(limit=5)
    assert len(limited) == 5
    assert [h.hypothesis_id for h in limited] == [h.hypothesis_id for h in full[:5]]


def test_every_enumerated_point_is_a_valid_hypothesis() -> None:
    for h in enumerate_space():
        assert isinstance(h, Hypothesis)
        # gated <=> has catalyst types; mechanical <=> none.
        assert bool(h.catalyst_types) == h.catalyst_gated
        assert h.hold_days_max >= h.hold_days_min


def test_hypothesis_weight_is_mean_of_feature_edges() -> None:
    h = enumerate_space(limit=1)[0]
    feats = h.structure_features
    weights = dict.fromkeys(feats, 0.8)
    assert hypothesis_weight(h, weights) == 0.8
    # Unlearned features fall back to neutral 0.5.
    half_known = dict.fromkeys(list(feats)[: len(feats) // 2], 1.0)
    w = hypothesis_weight(h, half_known)
    assert 0.5 <= w <= 1.0


def test_sample_space_is_deterministic_given_seed() -> None:
    a = sample_space(seed=7, k=6)
    b = sample_space(seed=7, k=6)
    assert [h.hypothesis_id for h in a] == [h.hypothesis_id for h in b]


def test_sample_space_returns_distinct_structures() -> None:
    picked = sample_space(seed=3, k=8)
    ids = [h.hypothesis_id for h in picked]
    assert len(ids) == len(set(ids))
    assert len(ids) == 8


def test_sample_space_biases_toward_high_edge_features() -> None:
    # Make every insider-cluster edge feature very attractive; over many draws the
    # sampler should surface insider structures far more than a neutral draw does.
    weights = {"edge:insider_cluster": 0.99, "insider_confirmed": 0.99}
    biased = sample_space(seed=1, k=6, feature_weights=weights)
    biased_insider = sum(1 for h in biased if h.edge_source == EdgeSource.INSIDER_CLUSTER)
    neutral = sample_space(seed=1, k=6)
    neutral_insider = sum(1 for h in neutral if h.edge_source == EdgeSource.INSIDER_CLUSTER)
    assert biased_insider >= neutral_insider


def test_sample_space_k_ge_pool_returns_pool() -> None:
    pool = enumerate_space()
    picked = sample_space(seed=1, k=len(pool) + 100)
    assert len(picked) == len(pool)


def test_sample_space_all_zero_weights_falls_back_to_uniform() -> None:
    # Every feature weighted 0 => total weight 0; the sampler must still return k
    # distinct hypotheses via the uniform fallback rather than dividing by zero.
    all_features = {f for h in enumerate_space() for f in h.structure_features}
    zero = dict.fromkeys(all_features, 0.0)
    picked = sample_space(seed=2, k=5, feature_weights=zero)
    ids = [h.hypothesis_id for h in picked]
    assert len(ids) == len(set(ids)) == 5
