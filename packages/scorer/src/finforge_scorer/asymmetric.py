"""Asymmetric Trade Scorecard — v2.0 (the canonical rubric).

A faithful, deterministic implementation of the 12-point asymmetric scorecard
that is the declared single source of truth for trade scoring (see
``docs/migrated/scorecard.md``). Unlike the legacy 12-criterion stub scorers in
``criterion_NN_*.py``, this engine encodes the real rubric:

* **Criterion 1** (probability of favorable resolution) is worth **0-3 points**;
  **criteria 2-10** are worth **1 point each** → **max 12**.
* **Stage 4 operational filters** gate a candidate *before* scoring (US-listed,
  ADV ≥ $5M, deployable instrument).
* **Stage 3 disqualifiers** eliminate a candidate *regardless of score*.
* Deploy bar: **≥7/12 = half size, ≥9/12 = full size**; sizing per the table.

The engine is intentionally pure: given ``AsymmetricInputs`` it returns an
``AsymmetricScorecard`` with no I/O, so it is trivially testable and replays
identically. "Partial credit forbidden; when in doubt, score 0" — every binary
line is all-or-nothing and every optional/unknown input defaults to *not earned*.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

RUBRIC_VERSION = "2.0"

# Criterion 1 probability tiers → points.
_P_TIER_3 = 0.85
_P_TIER_2 = 0.75
_P_TIER_1 = 0.65

# Thresholds.
FLOOR_COVERAGE_MIN = 0.40  # criterion 2: floor must cover ≥40% of price
KELLY_MIN = 0.50  # criterion 10: Kelly fraction ≥50%
MIN_DOLLAR_VOLUME = 5_000_000.0  # Stage 4: ADV ≥ $5M
CATALYST_WINDOW_MIN_DAYS = 90  # criterion 4: calendar-fixed within 90-180 days
CATALYST_WINDOW_MAX_DAYS = 180
NEAR_CERTAINTY_P = 0.90  # Stage 3 disqualifier 1
MAX_POSITION_USD = 2_000.0  # Stage 3 disqualifier 5 / single-position cap

DEPLOY_HALF = 7  # ≥7 = half size
DEPLOY_FULL = 9  # ≥9 = full size
MAX_POINTS = 12

MispricingSource = Literal["unrelated", "connected", "none"]


class AsymmetricInputs(BaseModel):
    """All parameters the v2.0 rubric needs to score one candidate.

    Mechanical fields (catalyst window, ADV, alignment, Kelly) can be derived
    from evidence; qualitative fields (precedent, evidence, tailwind) are
    analyst/LLM judgments. Anything left unset defaults to *not earned*.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    ticker: str = Field(min_length=1, max_length=10)

    # Criterion 1 — probability of favorable resolution (0..1).
    p_favorable: float = Field(ge=0.0, le=1.0)

    # Criterion 2 — structural downside floor as a fraction of current price.
    structural_floor_pct: float | None = Field(default=None, ge=0.0)
    # Criterion 3 / Stage-3 #2 — why the stock is mispriced.
    mispricing_source: MispricingSource = "none"
    # Criterion 4 — calendar-fixed catalyst; None means undefined/conditional.
    catalyst_days_out: int | None = None
    # Criteria 5-9 — qualitative judgments.
    has_independent_precedent: bool = False
    has_primary_evidence: bool = False
    has_secondary_evidence: bool = False
    has_institutional_tailwind: bool = False
    has_alignment_signal: bool = False
    # Criterion 10 — Kelly optimal fraction of bankroll (0..1). When left unset
    # but ``upside_to_target_pct`` and ``downside_to_floor_pct`` are both supplied,
    # it is computed mechanically (FF-0143).
    kelly_fraction: float | None = Field(default=None, ge=0.0)
    upside_to_target_pct: float | None = Field(default=None, ge=0.0)
    downside_to_floor_pct: float | None = Field(default=None, gt=0.0)

    # Stage 4 — operational pre-filters.
    us_listed: bool = True
    avg_dollar_volume: float | None = Field(default=None, ge=0.0)
    deployable_instrument: bool = True  # not options/OTC/SPAC-premium/leveraged ETF
    earnings_tracked: bool = True

    # Stage 3 — extra disqualifier inputs.
    single_data_point: bool = False
    prior_failure_same_asset: bool = False
    required_size_usd: float | None = Field(default=None, ge=0.0)


class CriterionPoints(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    criterion_id: int = Field(ge=1, le=10)
    name: str
    earned: int = Field(ge=0, le=3)
    maximum: int = Field(ge=1, le=3)
    rationale: str


class GateResult(BaseModel):
    """A Stage-4 filter or Stage-3 disqualifier outcome."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: int
    name: str
    # filters: True = passed; disqualifiers: True = fired.
    triggered: bool
    rationale: str


class AsymmetricScorecard(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    ticker: str
    rubric_version: str = RUBRIC_VERSION
    total_points: int = Field(ge=0, le=MAX_POINTS)
    criteria: list[CriterionPoints]
    operational_filters: list[GateResult]
    disqualifiers: list[GateResult]
    filters_passed: bool
    disqualified: bool
    deployable: bool
    deploy_band: Literal["full", "half", "none"]
    size_low_usd: int
    size_high_usd: int
    summary: str

    @property
    def fired_disqualifiers(self) -> list[GateResult]:
        return [d for d in self.disqualifiers if d.triggered]

    @property
    def failed_filters(self) -> list[GateResult]:
        return [f for f in self.operational_filters if not f.triggered]


def kelly_fraction(p: float, upside_to_target_pct: float, downside_to_floor_pct: float) -> float:
    """Full-Kelly optimal bet fraction for a binary payoff.

    ``f* = p - (1 - p) / b`` where ``b = upside / downside`` is the win/loss odds.
    A negative result (no edge) clamps to 0; the result is capped at 1.0. Both
    leg sizes are fractions of the current price (e.g. 0.6 = +60% to target,
    0.4 = -40% to the structural floor).
    """
    if downside_to_floor_pct <= 0.0:
        raise ValueError("downside_to_floor_pct must be positive")
    b = upside_to_target_pct / downside_to_floor_pct
    if b <= 0.0:
        return 0.0
    f_star = p - (1.0 - p) / b
    return max(0.0, min(1.0, f_star))


def effective_kelly(inp: AsymmetricInputs) -> float | None:
    """The Kelly fraction to score on: explicit value, else derived, else None."""
    if inp.kelly_fraction is not None:
        return inp.kelly_fraction
    if inp.upside_to_target_pct is not None and inp.downside_to_floor_pct is not None:
        return kelly_fraction(inp.p_favorable, inp.upside_to_target_pct, inp.downside_to_floor_pct)
    return None


def _score_p_favorable(p: float) -> tuple[int, str]:
    if p >= _P_TIER_3:
        return 3, f"P={p:.0%} ≥85% → 3 pts"
    if p >= _P_TIER_2:
        return 2, f"P={p:.0%} in 75-84% → 2 pts"
    if p >= _P_TIER_1:
        return 1, f"P={p:.0%} in 65-74% → 1 pt"
    return 0, f"P={p:.0%} <65% → 0 pts"


def _score_criteria(inp: AsymmetricInputs) -> list[CriterionPoints]:
    p_pts, p_why = _score_p_favorable(inp.p_favorable)

    floor_ok = (
        inp.structural_floor_pct is not None and inp.structural_floor_pct >= FLOOR_COVERAGE_MIN
    )
    window_ok = (
        inp.catalyst_days_out is not None
        and CATALYST_WINDOW_MIN_DAYS <= inp.catalyst_days_out <= CATALYST_WINDOW_MAX_DAYS
    )
    kelly = effective_kelly(inp)
    kelly_ok = kelly is not None and kelly >= KELLY_MIN

    return [
        CriterionPoints(
            criterion_id=1, name="P(favorable resolution)", earned=p_pts, maximum=3, rationale=p_why
        ),
        CriterionPoints(
            criterion_id=2,
            name="Structural downside floor ≥40%",
            earned=int(floor_ok),
            maximum=1,
            rationale=(
                f"floor covers {inp.structural_floor_pct:.0%} of price"
                if inp.structural_floor_pct is not None
                else "no structural floor provided"
            ),
        ),
        CriterionPoints(
            criterion_id=3,
            name="Mispricing unrelated to catalyst",
            earned=int(inp.mispricing_source == "unrelated"),
            maximum=1,
            rationale=f"mispricing source: {inp.mispricing_source}",
        ),
        CriterionPoints(
            criterion_id=4,
            name="Catalyst calendar-fixed 90-180d",
            earned=int(window_ok),
            maximum=1,
            rationale=(
                f"catalyst T-{inp.catalyst_days_out}d"
                if inp.catalyst_days_out is not None
                else "catalyst date undefined"
            ),
        ),
        CriterionPoints(
            criterion_id=5,
            name="Independent precedent",
            earned=int(inp.has_independent_precedent),
            maximum=1,
            rationale="precedent present" if inp.has_independent_precedent else "none",
        ),
        CriterionPoints(
            criterion_id=6,
            name="Primary evidence",
            earned=int(inp.has_primary_evidence),
            maximum=1,
            rationale="primary evidence present" if inp.has_primary_evidence else "none",
        ),
        CriterionPoints(
            criterion_id=7,
            name="Secondary evidence",
            earned=int(inp.has_secondary_evidence),
            maximum=1,
            rationale="secondary evidence present" if inp.has_secondary_evidence else "none",
        ),
        CriterionPoints(
            criterion_id=8,
            name="Institutional/regulatory tailwind",
            earned=int(inp.has_institutional_tailwind),
            maximum=1,
            rationale="tailwind present" if inp.has_institutional_tailwind else "none",
        ),
        CriterionPoints(
            criterion_id=9,
            name="Alignment signal",
            earned=int(inp.has_alignment_signal),
            maximum=1,
            rationale="alignment present" if inp.has_alignment_signal else "none",
        ),
        CriterionPoints(
            criterion_id=10,
            name="Kelly fraction ≥50%",
            earned=int(kelly_ok),
            maximum=1,
            rationale=(f"Kelly f*={kelly:.0%}" if kelly is not None else "Kelly not computed"),
        ),
    ]


def _operational_filters(inp: AsymmetricInputs) -> list[GateResult]:
    """Stage 4 — applied before scoring. ``triggered`` here means PASSED."""
    adv_ok = inp.avg_dollar_volume is not None and inp.avg_dollar_volume >= MIN_DOLLAR_VOLUME
    return [
        GateResult(
            id=1,
            name="US-listed common/ADR",
            triggered=inp.us_listed,
            rationale="US-listed" if inp.us_listed else "not US-listed — not deployable",
        ),
        GateResult(
            id=2,
            name="ADV ≥ $5M",
            triggered=adv_ok,
            rationale=(
                f"ADV ${inp.avg_dollar_volume:,.0f}"
                if inp.avg_dollar_volume is not None
                else "ADV unknown"
            ),
        ),
        GateResult(
            id=3,
            name="Deployable instrument",
            triggered=inp.deployable_instrument,
            rationale="single-name common/ADR"
            if inp.deployable_instrument
            else "options/OTC/SPAC/leveraged — excluded",
        ),
        GateResult(
            id=4,
            name="Earnings calendar tracked",
            triggered=inp.earnings_tracked,
            rationale="tracked" if inp.earnings_tracked else "not tracked",
        ),
    ]


def _disqualifiers(inp: AsymmetricInputs, floor_earned: bool) -> list[GateResult]:
    """Stage 3 — ``triggered`` means the disqualifier FIRED (eliminate)."""
    dq1 = (not floor_earned) and inp.p_favorable < NEAR_CERTAINTY_P
    dq2 = inp.mispricing_source == "connected"
    dq3 = inp.single_data_point and inp.prior_failure_same_asset
    dq4 = inp.catalyst_days_out is None or inp.catalyst_days_out < 0
    dq5 = inp.required_size_usd is not None and inp.required_size_usd > MAX_POSITION_USD
    return [
        GateResult(
            id=1,
            name="No floor AND P<90%",
            triggered=dq1,
            rationale="no structural floor and P below near-certainty" if dq1 else "ok",
        ),
        GateResult(
            id=2,
            name="Mispricing connected to catalyst",
            triggered=dq2,
            rationale="mispricing causally connected — no real edge" if dq2 else "ok",
        ),
        GateResult(
            id=3,
            name="Single data point AND prior failure",
            triggered=dq3,
            rationale="single unconfirmed data point with documented prior failure"
            if dq3
            else "ok",
        ),
        GateResult(
            id=4,
            name="Catalyst date undefined/past",
            triggered=dq4,
            rationale="catalyst date undefined, conditional, or in the past" if dq4 else "ok",
        ),
        GateResult(
            id=5,
            name="Required size > $2,000",
            triggered=dq5,
            rationale=(
                f"needs ${inp.required_size_usd:,.0f} > ${MAX_POSITION_USD:,.0f} cap"
                if dq5
                else "ok"
            ),
        ),
    ]


def _size_for(total: int) -> tuple[int, int]:
    """Position sizing table from scorecard.md."""
    if total >= 10:
        return 1800, 2000
    if total == DEPLOY_FULL:
        return 1500, 1800
    if total == 8:
        return 1200, 1500
    if total == DEPLOY_HALF:
        return 1000, 1200
    return 0, 0


def score_asymmetric(inputs: AsymmetricInputs) -> AsymmetricScorecard:
    """Score one candidate against the v2.0 asymmetric scorecard.

    Stage 4 filters and Stage 3 disqualifiers are evaluated alongside the
    points; a candidate is ``deployable`` only when it clears all filters,
    fires no disqualifier, and totals ≥7/12.
    """
    criteria = _score_criteria(inputs)
    total = sum(c.earned for c in criteria)
    floor_earned = next(c.earned for c in criteria if c.criterion_id == 2) == 1

    filters = _operational_filters(inputs)
    disqualifiers = _disqualifiers(inputs, floor_earned=floor_earned)
    filters_passed = all(f.triggered for f in filters)
    disqualified = any(d.triggered for d in disqualifiers)

    deployable = filters_passed and not disqualified and total >= DEPLOY_HALF
    if total >= DEPLOY_FULL:
        band: Literal["full", "half", "none"] = "full"
    elif total >= DEPLOY_HALF:
        band = "half"
    else:
        band = "none"
    size_low, size_high = _size_for(total) if deployable else (0, 0)

    if not filters_passed:
        failed = ", ".join(f.name for f in filters if not f.triggered)
        summary = f"{inputs.ticker}: filtered out pre-scoring ({failed})."
    elif disqualified:
        fired = ", ".join(d.name for d in disqualifiers if d.triggered)
        summary = f"{inputs.ticker}: {total}/12 but Stage-3 DISQUALIFIED ({fired})."
    elif deployable:
        summary = (
            f"{inputs.ticker}: {total}/12 — deployable at {band} size "
            f"(${size_low:,}-${size_high:,})."
        )
    else:
        summary = f"{inputs.ticker}: {total}/12 — below 7/12 deploy bar; not deployable."

    return AsymmetricScorecard(
        ticker=inputs.ticker,
        total_points=total,
        criteria=criteria,
        operational_filters=filters,
        disqualifiers=disqualifiers,
        filters_passed=filters_passed,
        disqualified=disqualified,
        deployable=deployable,
        deploy_band=band,
        size_low_usd=size_low,
        size_high_usd=size_high,
        summary=summary,
    )
