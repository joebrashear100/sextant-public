"""Monte Carlo EV + risk-of-ruin simulator (FF-0149).

Turns the framework's EV/Kelly claims into measured numbers, and acts as the
**go-live gate** for the automatic paper-trading loop: simulate thousands of
sequences of binary trades and report the distribution of outcomes, the
risk-of-ruin, and how the strategy holds up if our probability estimates are
systematically too optimistic.

Honest framing: this quantifies risk *under the supplied inputs* (P, upside,
downside). It does NOT validate those inputs — real calibration still needs
closed trades (FF-0072). Garbage in, garbage out.

Pure and deterministic: outcomes come from a seeded ``random.Random`` so a given
(specs, seed) always yields the same report.
"""

from __future__ import annotations

import random
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict, Field

# A binary catalyst resolves favorable with probability ``p_favorable``:
#   favorable -> position gains notional * upside_to_target_pct
#   else      -> position loses notional * downside_to_floor_pct
P_HAIRCUT = 0.10  # the miscalibration stress test: assume P is 10pts too high
_RUIN_FRACTION = 0.50  # "ruin" = equity ever falls to <= 50% of the starting bankroll


class TradeSpec(BaseModel):
    """One candidate binary trade's payoff geometry."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ticker: str
    p_favorable: float = Field(ge=0.0, le=1.0)
    upside_to_target_pct: float = Field(gt=0.0)
    downside_to_floor_pct: float = Field(gt=0.0)
    notional_usd: float = Field(gt=0.0)


class MonteCarloConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    starting_equity_usd: float = Field(default=100_000.0, gt=0.0)
    n_runs: int = Field(default=10_000, ge=100)


class Distribution(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    p5: float
    p50: float
    p95: float
    mean: float


class MonteCarloReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    n_runs: int
    n_trades_per_run: int
    starting_equity_usd: float
    ev_per_trade_pct: float  # analytic expected value per trade (fraction of notional)
    terminal_equity: Distribution
    max_drawdown_pct: Distribution
    risk_of_ruin: float  # fraction of runs that ever hit <= 50% of starting equity
    # P-miscalibration stress: same sim with every P reduced by P_HAIRCUT.
    stressed_ev_per_trade_pct: float
    stressed_risk_of_ruin: float


def _percentile(sorted_values: list[float], q: float) -> float:
    if not sorted_values:
        return 0.0
    idx = min(len(sorted_values) - 1, max(0, round(q * (len(sorted_values) - 1))))
    return sorted_values[idx]


def _distribution(values: list[float]) -> Distribution:
    s = sorted(values)
    return Distribution(
        p5=_percentile(s, 0.05),
        p50=_percentile(s, 0.50),
        p95=_percentile(s, 0.95),
        mean=sum(s) / len(s) if s else 0.0,
    )


def _ev_per_trade(specs: Sequence[TradeSpec], p_haircut: float = 0.0) -> float:
    """Mean per-trade EV as a fraction of notional, over the spec set."""
    if not specs:
        return 0.0
    total = 0.0
    for s in specs:
        p = max(0.0, s.p_favorable - p_haircut)
        total += p * s.upside_to_target_pct - (1.0 - p) * s.downside_to_floor_pct
    return total / len(specs)


def _simulate(
    specs: Sequence[TradeSpec],
    *,
    starting_equity: float,
    n_runs: int,
    rng: random.Random,
    p_haircut: float,
) -> tuple[list[float], list[float], float]:
    """Return (terminal_equities, max_drawdowns_pct, risk_of_ruin)."""
    terminals: list[float] = []
    drawdowns: list[float] = []
    ruin_floor = starting_equity * _RUIN_FRACTION
    ruined = 0
    for _ in range(n_runs):
        equity = starting_equity
        peak = starting_equity
        worst_dd = 0.0
        hit_ruin = False
        for spec in specs:
            p = max(0.0, spec.p_favorable - p_haircut)
            if rng.random() < p:
                equity += spec.notional_usd * spec.upside_to_target_pct
            else:
                equity -= spec.notional_usd * spec.downside_to_floor_pct
            peak = max(peak, equity)
            worst_dd = max(worst_dd, (peak - equity) / peak if peak > 0 else 0.0)
            if equity <= ruin_floor:
                hit_ruin = True
        terminals.append(equity)
        drawdowns.append(worst_dd)
        if hit_ruin:
            ruined += 1
    return terminals, drawdowns, ruined / n_runs if n_runs else 0.0


def simulate_strategy(
    specs: Sequence[TradeSpec],
    *,
    seed: int,
    config: MonteCarloConfig | None = None,
) -> MonteCarloReport:
    """Run the Monte Carlo simulation deterministically for ``seed``."""
    cfg = config or MonteCarloConfig()
    base_rng = random.Random(seed)  # noqa: S311 - simulation RNG, not cryptographic
    terminals, drawdowns, ruin = _simulate(
        specs,
        starting_equity=cfg.starting_equity_usd,
        n_runs=cfg.n_runs,
        rng=base_rng,
        p_haircut=0.0,
    )
    stress_rng = random.Random(seed + 1)  # noqa: S311 - simulation RNG, not cryptographic
    _, _, stress_ruin = _simulate(
        specs,
        starting_equity=cfg.starting_equity_usd,
        n_runs=cfg.n_runs,
        rng=stress_rng,
        p_haircut=P_HAIRCUT,
    )
    return MonteCarloReport(
        n_runs=cfg.n_runs,
        n_trades_per_run=len(specs),
        starting_equity_usd=cfg.starting_equity_usd,
        ev_per_trade_pct=_ev_per_trade(specs),
        terminal_equity=_distribution(terminals),
        max_drawdown_pct=_distribution(drawdowns),
        risk_of_ruin=ruin,
        stressed_ev_per_trade_pct=_ev_per_trade(specs, p_haircut=P_HAIRCUT),
        stressed_risk_of_ruin=stress_ruin,
    )


def passes_go_live_gate(
    report: MonteCarloReport,
    *,
    min_ev_pct: float = 0.0,
    max_ruin: float = 0.05,
) -> bool:
    """Gate the auto-loop: positive EV *and* tolerable ruin, even under the stress.

    Defaults: EV per trade must be > 0 and risk-of-ruin <= 5%, both holding when
    every probability is haircut by ``P_HAIRCUT``.
    """
    return (
        report.ev_per_trade_pct > min_ev_pct
        and report.risk_of_ruin <= max_ruin
        and report.stressed_ev_per_trade_pct > min_ev_pct
        and report.stressed_risk_of_ruin <= max_ruin
    )
