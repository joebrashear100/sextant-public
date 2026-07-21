"""Behavior detector tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from finforge_behavior.anchoring import detect_anchoring
from finforge_behavior.cooling_off import detect_cooling_off
from finforge_behavior.loss_aversion import detect_loss_aversion
from finforge_behavior.narrative_momentum import detect_narrative_momentum
from finforge_behavior.overtrading import detect_overtrading
from finforge_store.db import EvidenceStore

NOW = datetime(2026, 5, 15, 12, tzinfo=UTC)


def _store(tmp_path):  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def _add_trade(
    store: EvidenceStore,
    *,
    trade_id: str,
    ticker: str,
    side: str,
    when: datetime,
    notes: str = "",
) -> None:
    store.conn.execute(
        "INSERT INTO trades (trade_id, ticker, side, shares, price, "
        "executed_at, account_id, notes) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (trade_id, ticker, side, "10", "5.0", when.isoformat(), "acct", notes),
    )


def test_cooling_off_fires_on_recent_loss(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _add_trade(
        store,
        trade_id="t1",
        ticker="MNKD",
        side="sell",
        when=NOW - timedelta(hours=2),
        notes="hard loss",
    )
    flag = detect_cooling_off(store, now=NOW)
    assert flag is not None
    assert flag.pattern_id == "L-001"
    store.close()


def test_cooling_off_silent_on_no_recent_loss(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _add_trade(store, trade_id="t1", ticker="MNKD", side="buy", when=NOW - timedelta(hours=2))
    assert detect_cooling_off(store, now=NOW) is None
    store.close()


def test_overtrading_fires_above_threshold(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    # 5 baseline trades in 150d, 5 recent trades in 30d => big ratio
    for i in range(5):
        _add_trade(
            store,
            trade_id=f"b{i}",
            ticker="MNKD",
            side="buy",
            when=NOW - timedelta(days=60 + i),
        )
    for i in range(5):
        _add_trade(
            store,
            trade_id=f"r{i}",
            ticker="MNKD",
            side="buy",
            when=NOW - timedelta(days=2 + i),
        )
    flag = detect_overtrading(store, now=NOW)
    assert flag is not None
    assert flag.pattern_id == "L-004"
    store.close()


def test_overtrading_silent_on_no_baseline(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    assert detect_overtrading(store, now=NOW) is None
    store.close()


def test_loss_aversion_detects_holding_asymmetry(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    # 6 losers held > 6 winners held (loss-aversion pattern)
    for i in range(6):
        _add_trade(
            store,
            trade_id=f"wb{i}",
            ticker=f"W{i}",
            side="buy",
            when=NOW - timedelta(days=300 + i),
        )
        _add_trade(
            store,
            trade_id=f"ws{i}",
            ticker=f"W{i}",
            side="sell",
            when=NOW - timedelta(days=297 + i),
        )
    for i in range(6):
        _add_trade(
            store,
            trade_id=f"lb{i}",
            ticker=f"L{i}",
            side="buy",
            when=NOW - timedelta(days=200 + i),
        )
        _add_trade(
            store,
            trade_id=f"ls{i}",
            ticker=f"L{i}",
            side="sell",
            when=NOW - timedelta(days=20 + i),
            notes="loss realized",
        )
    flag = detect_loss_aversion(store, now=NOW)
    assert flag is not None
    assert flag.pattern_id == "L-002"
    store.close()


def test_loss_aversion_silent_under_sample_size(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    assert detect_loss_aversion(store, now=NOW) is None
    store.close()


def test_anchoring_stub_returns_none(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    assert detect_anchoring(store, now=NOW) is None
    store.close()


def test_narrative_momentum_stub_returns_none(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    assert detect_narrative_momentum(store, now=NOW) is None
    store.close()
