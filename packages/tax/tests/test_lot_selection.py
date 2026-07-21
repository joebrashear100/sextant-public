"""Lot selection tests."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from finforge_core.models.portfolio import Lot
from finforge_tax.lot_selection import choose_lot


def _lot(lot_id: str, shares: str, basis: str, acquired: date) -> Lot:
    return Lot(
        lot_id=lot_id,
        ticker="MNKD",
        acquired_at=acquired,
        shares=Decimal(shares),
        cost_basis_per_share=Decimal(basis),
        account_id="acct-1",
    )


def test_hifo_when_no_market_price() -> None:
    lots = [
        _lot("L1", "10", "5.00", date(2025, 1, 1)),
        _lot("L2", "10", "8.00", date(2025, 6, 1)),
        _lot("L3", "10", "3.00", date(2026, 3, 1)),
    ]
    c = choose_lot(available_lots=lots, shares_to_sell=Decimal("15"))
    # HIFO: take L2 first (8.00), then L1 (5.00).
    assert c.selected[0][0] == "L2"
    assert c.selected[1][0] == "L1"
    assert c.total_shares == Decimal("15")
    assert c.total_basis == Decimal("10") * Decimal("8.00") + Decimal("5") * Decimal("5.00")


def test_prefers_short_term_loss_with_market_price() -> None:
    lots = [
        _lot("LT_GAIN", "10", "3.00", date(2024, 1, 1)),
        _lot("ST_LOSS", "10", "8.00", date(2026, 3, 1)),
    ]
    c = choose_lot(
        available_lots=lots,
        shares_to_sell=Decimal("5"),
        sell_date=date(2026, 5, 15),
        market_price=Decimal("5.00"),
    )
    assert c.selected[0][0] == "ST_LOSS"


def test_insufficient_lots_raises() -> None:
    lots = [_lot("L1", "5", "5.00", date(2025, 1, 1))]
    with pytest.raises(ValueError, match="Insufficient"):
        choose_lot(available_lots=lots, shares_to_sell=Decimal("10"))
