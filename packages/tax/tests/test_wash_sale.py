"""Wash-sale tests."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

from finforge_store.db import EvidenceStore
from finforge_tax.wash_sale import check_wash_sale


def _store(tmp_path):  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def _add_trade(store: EvidenceStore, *, ticker: str, side: str, when: datetime, price: str) -> None:
    store.conn.execute(
        "INSERT INTO trades (trade_id, ticker, side, shares, price, executed_at, account_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (f"t-{when.isoformat()}-{side}", ticker, side, "10", price, when.isoformat(), "acct-1"),
    )


def test_no_wash_sale_when_no_recent_buys(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    r = check_wash_sale(store, ticker="MNKD", sell_date=date(2026, 5, 15))
    assert r.is_wash_sale is False
    store.close()


def test_wash_sale_detects_recent_buy(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    when = datetime(2026, 5, 1, 12, tzinfo=UTC)
    _add_trade(store, ticker="MNKD", side="buy", when=when, price="5.0")
    r = check_wash_sale(store, ticker="MNKD", sell_date=date(2026, 5, 15))
    assert r.is_wash_sale is True
    assert date(2026, 5, 1) in r.blocking_buy_dates
    store.close()


def test_outside_window_not_wash_sale(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    when = datetime(2025, 1, 1, 12, tzinfo=UTC)
    _add_trade(store, ticker="MNKD", side="buy", when=when, price="5.0")
    r = check_wash_sale(store, ticker="MNKD", sell_date=date(2026, 5, 15))
    assert r.is_wash_sale is False
    store.close()


def test_other_ticker_does_not_match(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    when = datetime(2026, 5, 1, 12, tzinfo=UTC)
    _add_trade(store, ticker="VOO", side="buy", when=when, price="5.0")
    r = check_wash_sale(store, ticker="MNKD", sell_date=date(2026, 5, 15))
    assert r.is_wash_sale is False
    _ = Decimal  # use import
    store.close()
