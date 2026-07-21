"""Tests for the v2.0 Asymmetric Trade Scorecard engine."""

from __future__ import annotations

import pytest
from finforge_scorer.asymmetric import (
    AsymmetricInputs,
    effective_kelly,
    kelly_fraction,
    score_asymmetric,
)
from hypothesis import given
from hypothesis import strategies as st


def _deployable_inputs(**overrides: object) -> AsymmetricInputs:
    """A clean 12/12 deployable baseline; override fields per test."""
    base: dict[str, object] = {
        "ticker": "TEST",
        "p_favorable": 0.86,
        "structural_floor_pct": 0.55,
        "mispricing_source": "unrelated",
        "catalyst_days_out": 120,
        "has_independent_precedent": True,
        "has_primary_evidence": True,
        "has_secondary_evidence": True,
        "has_institutional_tailwind": True,
        "has_alignment_signal": True,
        "kelly_fraction": 0.62,
        "us_listed": True,
        "avg_dollar_volume": 25_000_000.0,
        "deployable_instrument": True,
        "earnings_tracked": True,
        "single_data_point": False,
        "prior_failure_same_asset": False,
        "required_size_usd": 1500.0,
    }
    base.update(overrides)
    return AsymmetricInputs(**base)  # type: ignore[arg-type]


def test_perfect_card_is_12_and_full_size() -> None:
    card = score_asymmetric(_deployable_inputs())
    assert card.total_points == 12
    assert card.deployable is True
    assert card.disqualified is False
    assert card.filters_passed is True
    assert card.deploy_band == "full"
    assert (card.size_low_usd, card.size_high_usd) == (1800, 2000)


@pytest.mark.parametrize(
    ("p", "expected_pts"),
    [(0.90, 3), (0.85, 3), (0.84, 2), (0.75, 2), (0.74, 1), (0.65, 1), (0.64, 0), (0.10, 0)],
)
def test_probability_tiers(p: float, expected_pts: int) -> None:
    card = score_asymmetric(_deployable_inputs(p_favorable=p, structural_floor_pct=0.55))
    c1 = next(c for c in card.criteria if c.criterion_id == 1)
    assert c1.earned == expected_pts


def test_no_floor_and_p_below_90_disqualifies() -> None:
    # VERA-style: scores ≥7 but Stage-3 disqualified (no floor, P<90%).
    card = score_asymmetric(
        _deployable_inputs(
            p_favorable=0.80,  # +2, and <0.90
            structural_floor_pct=None,  # criterion 2 = 0 → DQ#1 trips
            has_independent_precedent=False,
            has_secondary_evidence=False,
            has_alignment_signal=False,
        )
    )
    # P(+2) + mispricing(+1) + window(+1) + primary(+1) + tailwind(+1) + Kelly(+1) = 7
    assert card.total_points == 7
    assert card.disqualified is True
    assert card.deployable is False
    assert any(d.id == 1 and d.triggered for d in card.disqualifiers)
    assert "DISQUALIFIED" in card.summary


def test_low_adv_is_filtered_before_scoring() -> None:
    card = score_asymmetric(_deployable_inputs(avg_dollar_volume=1_000_000.0))
    assert card.filters_passed is False
    assert card.deployable is False
    assert any(f.id == 2 and not f.triggered for f in card.operational_filters)
    assert "filtered out" in card.summary


def test_non_us_listed_is_filtered() -> None:
    card = score_asymmetric(_deployable_inputs(us_listed=False))
    assert card.filters_passed is False
    assert card.deployable is False


def test_undefined_catalyst_date_disqualifies() -> None:
    card = score_asymmetric(_deployable_inputs(catalyst_days_out=None))
    assert any(d.id == 4 and d.triggered for d in card.disqualifiers)
    assert card.deployable is False


def test_mispricing_connected_disqualifies() -> None:
    card = score_asymmetric(_deployable_inputs(mispricing_source="connected"))
    assert any(d.id == 2 and d.triggered for d in card.disqualifiers)
    assert card.deployable is False


def test_single_data_point_with_prior_failure_disqualifies() -> None:
    card = score_asymmetric(
        _deployable_inputs(single_data_point=True, prior_failure_same_asset=True)
    )
    assert any(d.id == 3 and d.triggered for d in card.disqualifiers)
    assert card.deployable is False


def test_oversized_position_disqualifies() -> None:
    card = score_asymmetric(_deployable_inputs(required_size_usd=2_500.0))
    assert any(d.id == 5 and d.triggered for d in card.disqualifiers)
    assert card.deployable is False


def test_catalyst_window_only_earns_inside_90_to_180() -> None:
    inside = score_asymmetric(_deployable_inputs(catalyst_days_out=120))
    outside_near = score_asymmetric(_deployable_inputs(catalyst_days_out=54))
    assert next(c for c in inside.criteria if c.criterion_id == 4).earned == 1
    assert next(c for c in outside_near.criteria if c.criterion_id == 4).earned == 0
    # ...but a defined near-term date is a scoring penalty, not a disqualifier.
    assert all(not d.triggered or d.id != 4 for d in outside_near.disqualifiers)


@pytest.mark.parametrize(
    ("drop_fields", "expected_total", "expected_band", "expected_size"),
    [
        ([], 12, "full", (1800, 2000)),
        (
            ["has_alignment_signal", "has_secondary_evidence", "has_institutional_tailwind"],
            9,
            "full",
            (1500, 1800),
        ),
        (
            [
                "has_alignment_signal",
                "has_secondary_evidence",
                "has_institutional_tailwind",
                "has_primary_evidence",
            ],
            8,
            "half",
            (1200, 1500),
        ),
        (
            [
                "has_alignment_signal",
                "has_secondary_evidence",
                "has_institutional_tailwind",
                "has_primary_evidence",
                "has_independent_precedent",
            ],
            7,
            "half",
            (1000, 1200),
        ),
    ],
)
def test_sizing_bands(
    drop_fields: list[str],
    expected_total: int,
    expected_band: str,
    expected_size: tuple[int, int],
) -> None:
    overrides: dict[str, object] = dict.fromkeys(drop_fields, False)
    card = score_asymmetric(_deployable_inputs(**overrides))
    assert card.total_points == expected_total
    assert card.deploy_band == expected_band
    assert (card.size_low_usd, card.size_high_usd) == expected_size


def test_below_bar_is_not_deployable() -> None:
    # Strip enough to fall under 7.
    card = score_asymmetric(
        _deployable_inputs(
            p_favorable=0.64,  # 0 pts
            has_primary_evidence=False,
            has_secondary_evidence=False,
            has_institutional_tailwind=False,
            has_alignment_signal=False,
        )
    )
    assert card.total_points < 7
    assert card.deployable is False
    assert card.deploy_band == "none"
    assert (card.size_low_usd, card.size_high_usd) == (0, 0)


# ---- Kelly fraction (FF-0143) ----


def test_kelly_formula() -> None:
    # p=0.6, upside 0.6, downside 0.4 -> b=1.5, f* = 0.6 - 0.4/1.5 = 0.3333...
    assert kelly_fraction(0.6, 0.6, 0.4) == pytest.approx(0.33333, abs=1e-4)


def test_kelly_no_edge_clamps_to_zero() -> None:
    # p=0.5, upside 0.4, downside 0.6 -> negative -> 0.
    assert kelly_fraction(0.5, 0.4, 0.6) == 0.0


def test_kelly_caps_at_one() -> None:
    # f* = p - (1-p)/b <= p, so it only reaches 1.0 at certainty (p=1).
    assert kelly_fraction(1.0, 0.6, 0.4) == 1.0


def test_kelly_zero_downside_raises() -> None:
    with pytest.raises(ValueError, match="downside"):
        kelly_fraction(0.6, 0.6, 0.0)


def test_effective_kelly_prefers_explicit() -> None:
    inp = AsymmetricInputs(ticker="X", p_favorable=0.8, kelly_fraction=0.7)
    assert effective_kelly(inp) == 0.7


def test_effective_kelly_derives_from_legs() -> None:
    inp = AsymmetricInputs(
        ticker="X", p_favorable=0.8, upside_to_target_pct=0.6, downside_to_floor_pct=0.4
    )
    # f* = 0.8 - 0.2/1.5 = 0.6667
    assert effective_kelly(inp) == pytest.approx(0.66667, abs=1e-4)


def test_effective_kelly_none_when_no_inputs() -> None:
    assert effective_kelly(AsymmetricInputs(ticker="X", p_favorable=0.8)) is None


def test_derived_kelly_earns_criterion_10() -> None:
    card = score_asymmetric(
        AsymmetricInputs(
            ticker="X",
            p_favorable=0.85,
            upside_to_target_pct=0.8,
            downside_to_floor_pct=0.4,
        )
    )
    c10 = next(c for c in card.criteria if c.criterion_id == 10)
    assert c10.earned == 1  # derived Kelly >= 50%


@given(
    p=st.floats(min_value=0.0, max_value=1.0),
    up=st.floats(min_value=0.01, max_value=10.0),
    down=st.floats(min_value=0.01, max_value=10.0),
)
def test_kelly_bounded_unit_interval(p: float, up: float, down: float) -> None:
    f = kelly_fraction(p, up, down)
    assert 0.0 <= f <= 1.0


@given(
    p_lo=st.floats(min_value=0.0, max_value=0.5),
    delta=st.floats(min_value=0.0, max_value=0.5),
)
def test_kelly_monotonic_in_probability(p_lo: float, delta: float) -> None:
    # Higher win probability never lowers the Kelly fraction at fixed odds.
    assert kelly_fraction(p_lo, 0.6, 0.4) <= kelly_fraction(p_lo + delta, 0.6, 0.4)
