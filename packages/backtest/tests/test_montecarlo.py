"""Tests for the Monte Carlo EV + risk-of-ruin simulator (FF-0149)."""

from __future__ import annotations

from finforge_backtest.montecarlo import (
    MonteCarloConfig,
    TradeSpec,
    passes_go_live_gate,
    simulate_strategy,
)

_CFG = MonteCarloConfig(starting_equity_usd=100_000.0, n_runs=2_000)


def _spec(p: float, up: float, down: float, notional: float = 2_000.0) -> TradeSpec:
    return TradeSpec(
        ticker="X",
        p_favorable=p,
        upside_to_target_pct=up,
        downside_to_floor_pct=down,
        notional_usd=notional,
    )


def test_determinism_same_seed() -> None:
    specs = [_spec(0.8, 0.6, 0.4), _spec(0.7, 0.5, 0.5)]
    a = simulate_strategy(specs, seed=42, config=_CFG)
    b = simulate_strategy(specs, seed=42, config=_CFG)
    assert a == b


def test_positive_ev_grows_equity_with_low_ruin() -> None:
    specs = [_spec(0.9, 1.0, 0.5) for _ in range(10)]
    report = simulate_strategy(specs, seed=1, config=_CFG)
    assert report.ev_per_trade_pct > 0  # 0.9*1.0 - 0.1*0.5 = 0.85
    assert report.terminal_equity.p50 > _CFG.starting_equity_usd
    assert report.risk_of_ruin == 0.0
    assert passes_go_live_gate(report) is True


def test_negative_ev_high_ruin_fails_gate() -> None:
    # Mostly-losing bets on a small bankroll -> ruin.
    cfg = MonteCarloConfig(starting_equity_usd=10_000.0, n_runs=2_000)
    specs = [_spec(0.1, 0.5, 1.0) for _ in range(10)]
    report = simulate_strategy(specs, seed=7, config=cfg)
    assert report.ev_per_trade_pct < 0
    assert report.risk_of_ruin > 0.5
    assert passes_go_live_gate(report) is False


def test_stress_lowers_ev_and_ruin_is_worse_or_equal() -> None:
    specs = [_spec(0.8, 0.8, 0.5) for _ in range(8)]
    report = simulate_strategy(specs, seed=3, config=_CFG)
    assert report.stressed_ev_per_trade_pct < report.ev_per_trade_pct
    assert report.stressed_risk_of_ruin >= report.risk_of_ruin


def test_marginal_strategy_can_fail_only_under_stress() -> None:
    # Positive base EV but thin; with symmetric payoff EV=(2p-1)*0.5, so p=0.55
    # gives +0.05 base but the 0.10 P haircut (p->0.45) flips it to -0.05.
    specs = [_spec(0.55, 0.5, 0.5) for _ in range(5)]
    report = simulate_strategy(specs, seed=5, config=_CFG)
    assert report.ev_per_trade_pct > 0
    assert report.stressed_ev_per_trade_pct < 0
    assert passes_go_live_gate(report) is False  # stressed EV gate trips


def test_empty_specs_does_not_pass_gate() -> None:
    report = simulate_strategy([], seed=1, config=_CFG)
    assert report.ev_per_trade_pct == 0.0
    assert passes_go_live_gate(report) is False
