"""The parameterized strategy space — Level 1 of the meta generator.

Level 0 hard-codes one strategy (the 12-point scorecard on curated catalysts).
Level 1 stops hard-coding: it defines strategies as points in a *space* of axes
(edge source x catalyst grouping x gates x holding window) and lets the machine
enumerate or sample that space. Each point is a :class:`Hypothesis`.

Two ways to draw from the space:

- :func:`enumerate_space` — bounded cartesian walk over the axes. Deterministic;
  the seed shelf a fresh population starts from.
- :func:`sample_space` — a *weighted* draw biased by per-feature edge weights
  (the Level-3 feedback: structures that have paid get sampled more). Determinism
  is preserved by requiring an explicit ``seed`` — no wall-clock/global RNG — so a
  run is reproducible and unit-testable.

Weights are consumed through :func:`hypothesis_weight`, which scores a candidate
by the geometric-ish mean of its features' learned edges (neutral 0.5 when a
feature is unlearned). This is the seam where "what the machine learned pays"
steers "what the machine proposes next".
"""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence

from finforge_core.enums import CatalystType, EdgeSource, HypothesisOrigin
from finforge_core.models.hypothesis import Hypothesis

# -- axes of the space --------------------------------------------------------
# Each axis is a small, curated set of choices; the product is the strategy space.
# Kept intentionally compact so enumeration stays bounded and every point is a
# coherent, executable strategy rather than nonsense combinatorics.

_CATALYST_GROUPS: tuple[tuple[str, tuple[CatalystType, ...]], ...] = (
    ("merger-arb", (CatalystType.MERGER_CLOSE, CatalystType.TENDER_OFFER)),
    ("antitrust", (CatalystType.ANTITRUST_DECISION, CatalystType.COURT_RULING)),
    ("biotech", (CatalystType.PDUFA, CatalystType.FDA_ADVCOM, CatalystType.TRIAL_READOUT)),
    ("special-sit", (CatalystType.SPINOFF, CatalystType.INDEX_INCLUSION)),
    ("distress", (CatalystType.BANKRUPTCY_EMERGENCE,)),
)

# Which edge sources are coherent for a catalyst-gated vs a mechanical structure.
_CATALYST_EDGES: tuple[EdgeSource, ...] = (
    EdgeSource.CATALYST_BASE_RATE,
    EdgeSource.MISPRICING_CONNECTED,
    EdgeSource.STRUCTURAL_FLOOR,
    EdgeSource.INSIDER_CLUSTER,
)
_MECHANICAL_EDGES: tuple[EdgeSource, ...] = (
    EdgeSource.MISPRICING_UNRELATED,
    EdgeSource.TECHNICAL_REVERSION,
    EdgeSource.INSTITUTIONAL_TAILWIND,
)

# Gate toggles paired with the edge they express, so the seed population spans
# "bare" and "gated" variants of each structure.
_GATE_VARIANTS: tuple[tuple[bool, bool, bool], ...] = (
    (False, False, False),  # bare
    (True, False, False),  # floor-gated
    (True, True, False),  # floor + insider
    (False, False, True),  # evidence-gated
)

_HOLD_WINDOWS: tuple[tuple[int, int], ...] = ((5, 90), (30, 180))
_DEFAULT_MIN_ADV_USD = 5_000_000.0
_NEUTRAL_WEIGHT = 0.5

# Options-positioning seed axes (ADR-0034): bare, each gate alone, and both
# together - spans the same "bare vs. gated" spirit as _GATE_VARIANTS above,
# just over the two options-positioning-specific gates instead of the three
# catalyst-structure ones.
_OPTIONS_POSITIONING_GATE_VARIANTS: tuple[tuple[bool, bool], ...] = (
    (False, False),
    (True, False),
    (False, True),
    (True, True),
)


def _seed_hypothesis(
    *,
    edge_source: EdgeSource,
    catalyst_gated: bool,
    catalyst_types: tuple[CatalystType, ...],
    gates: tuple[bool, bool, bool],
    hold: tuple[int, int],
) -> Hypothesis:
    """Assemble one coherent seed :class:`Hypothesis` from a point in the space."""
    require_floor, require_insider, require_evidence = gates
    label = ", ".join(c.value for c in catalyst_types) if catalyst_gated else "mechanical universe"
    gate_bits = [
        b
        for b, on in (
            ("floor", require_floor),
            ("insider", require_insider),
            ("evidence", require_evidence),
        )
        if on
    ]
    gate_str = f" [{'+'.join(gate_bits)}]" if gate_bits else ""
    return Hypothesis(
        name=f"{edge_source.value} on {label}{gate_str}",
        thesis=(
            f"Structures trading {edge_source.value} over {label} are expected to be "
            f"mispriced; gates={gate_bits or 'none'}, hold {hold[0]}-{hold[1]}d."
        ),
        edge_source=edge_source,
        catalyst_gated=catalyst_gated,
        catalyst_types=catalyst_types,
        min_adv_usd=_DEFAULT_MIN_ADV_USD,
        require_structural_floor=require_floor,
        require_insider_cluster=require_insider,
        require_primary_evidence=require_evidence,
        hold_days_min=hold[0],
        hold_days_max=hold[1],
        origin=HypothesisOrigin.SEED,
    )


def _seed_options_positioning_hypothesis(
    *, gates: tuple[bool, bool], hold: tuple[int, int]
) -> Hypothesis:
    """Assemble one options-positioning seed :class:`Hypothesis` (ADR-0034)."""
    require_iv_rank, require_unusual_volume = gates
    gate_bits = [
        b
        for b, on in (("iv_rank", require_iv_rank), ("unusual_volume", require_unusual_volume))
        if on
    ]
    gate_str = f" [{'+'.join(gate_bits)}]" if gate_bits else ""
    return Hypothesis(
        name=f"{EdgeSource.OPTIONS_POSITIONING.value}{gate_str}",
        thesis=(
            "Informed options-market positioning (elevated IV rank and/or an options "
            "volume/OI spike) leads a move in the underlying equity; "
            f"gates={gate_bits or 'none'}, hold {hold[0]}-{hold[1]}d."
        ),
        edge_source=EdgeSource.OPTIONS_POSITIONING,
        catalyst_gated=False,
        require_iv_rank_extreme=require_iv_rank,
        require_unusual_options_volume=require_unusual_volume,
        hold_days_min=hold[0],
        hold_days_max=hold[1],
        origin=HypothesisOrigin.SEED,
    )


def enumerate_space(*, limit: int | None = None) -> list[Hypothesis]:
    """Deterministic bounded walk over the whole space, deduped by ``hypothesis_id``.

    Yields catalyst-gated points (one per catalyst group x coherent edge x gate x
    hold window) then mechanical points. ``limit`` truncates the (stable) order so
    callers can ask for "the first N seeds" reproducibly.
    """
    out: list[Hypothesis] = []
    seen: set[str] = set()

    def _add(h: Hypothesis) -> None:
        if h.hypothesis_id not in seen:
            seen.add(h.hypothesis_id)
            out.append(h)

    for _label, catalyst_types in _CATALYST_GROUPS:
        for edge in _CATALYST_EDGES:
            for gates in _GATE_VARIANTS:
                for hold in _HOLD_WINDOWS:
                    _add(
                        _seed_hypothesis(
                            edge_source=edge,
                            catalyst_gated=True,
                            catalyst_types=catalyst_types,
                            gates=gates,
                            hold=hold,
                        )
                    )
    for edge in _MECHANICAL_EDGES:
        for hold in _HOLD_WINDOWS:
            _add(
                _seed_hypothesis(
                    edge_source=edge,
                    catalyst_gated=False,
                    catalyst_types=(),
                    gates=(False, False, False),
                    hold=hold,
                )
            )
    for opt_gates in _OPTIONS_POSITIONING_GATE_VARIANTS:
        for hold in _HOLD_WINDOWS:
            _add(_seed_options_positioning_hypothesis(gates=opt_gates, hold=hold))
    return out[:limit] if limit is not None else out


def hypothesis_weight(hypothesis: Hypothesis, feature_weights: Mapping[str, float]) -> float:
    """Sampling weight for a candidate: mean learned edge over its features.

    Each feature contributes its learned posterior (or the neutral 0.5 when the
    meta-learner has no row yet), and the candidate's weight is their arithmetic
    mean. So a structure made entirely of high-edge features outranks one built
    from features that have historically lost — which is exactly the Level-3
    signal steering Level-1 sampling. A hypothesis with no features scores neutral.
    """
    feats = hypothesis.structure_features
    if not feats:
        return _NEUTRAL_WEIGHT
    total = sum(feature_weights.get(f, _NEUTRAL_WEIGHT) for f in feats)
    return total / len(feats)


def sample_space(
    *,
    seed: int,
    k: int,
    feature_weights: Mapping[str, float] | None = None,
    candidates: Sequence[Hypothesis] | None = None,
) -> list[Hypothesis]:
    """Draw ``k`` distinct hypotheses, weighted toward high learned-edge structures.

    Deterministic given ``seed`` (an explicit ``random.Random(seed)`` — never the
    global RNG or wall-clock — so runs reproduce and tests pin exact draws).
    ``feature_weights`` biases the draw (empty == uniform-ish neutral);
    ``candidates`` defaults to the full enumerated space. Sampling is
    without-replacement so the same structure is never returned twice.
    """
    pool = list(candidates) if candidates is not None else enumerate_space()
    if k >= len(pool):
        return pool
    weights = feature_weights or {}
    rng = random.Random(seed)  # noqa: S311  # not cryptographic; reproducibility is the point
    scored = [(hypothesis_weight(h, weights), h) for h in pool]
    chosen: list[Hypothesis] = []
    remaining = scored
    for _ in range(k):
        total = sum(w for w, _ in remaining)
        if total <= 0:  # all-zero weights: fall back to uniform over what's left
            idx = rng.randrange(len(remaining))
        else:
            target = rng.uniform(0, total)
            cumulative = 0.0
            idx = len(remaining) - 1
            for i, (w, _) in enumerate(remaining):
                cumulative += w
                if cumulative >= target:
                    idx = i
                    break
        chosen.append(remaining[idx][1])
        remaining = remaining[:idx] + remaining[idx + 1 :]
    return chosen
