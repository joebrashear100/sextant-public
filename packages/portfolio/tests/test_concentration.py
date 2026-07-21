"""Concentration tests."""

from __future__ import annotations

from finforge_portfolio.concentration import compute_concentration


def test_empty_returns_zeros() -> None:
    r = compute_concentration({})
    assert r.largest_pct == 0.0
    assert r.cap_breached is False


def test_single_ticker() -> None:
    r = compute_concentration({"VOO": 0.6})
    assert r.largest_ticker == "VOO"
    assert r.largest_pct == 0.6
    assert r.cap_breached is True


def test_top_5() -> None:
    weights = {f"T{i}": 0.1 for i in range(7)}
    r = compute_concentration(weights, cap_threshold_pct=0.15)
    assert abs(r.top_5_pct - 0.5) < 1e-9
    assert r.cap_breached is False


def test_threshold_boundary() -> None:
    r = compute_concentration({"X": 0.05}, cap_threshold_pct=0.05)
    assert r.cap_breached is False
    r = compute_concentration({"X": 0.06}, cap_threshold_pct=0.05)
    assert r.cap_breached is True
