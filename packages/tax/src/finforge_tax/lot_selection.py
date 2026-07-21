"""Tax-optimal lot selection for a sell.

Default policy: HIFO (highest-cost-first) for short-term holdings to minimize
realized gains; LIFO consideration for long-term-eligible lots.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, timedelta
from decimal import Decimal

from finforge_core.models.portfolio import Lot
from pydantic import BaseModel, ConfigDict

LONG_TERM_THRESHOLD_DAYS = 366


class LotChoice(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    selected: list[tuple[str, Decimal]]  # (lot_id, shares)
    total_basis: Decimal
    total_shares: Decimal
    rationale: str


def choose_lot(
    *,
    available_lots: Sequence[Lot],
    shares_to_sell: Decimal,
    sell_date: date | None = None,
    market_price: Decimal | None = None,
) -> LotChoice:
    """Pick lots to satisfy `shares_to_sell` minimizing tax impact.

    Heuristic: sort by tax-cost = (cost_basis - market_price) * (long_term_factor),
    then take from the most "loss-favored" first. If no market_price provided,
    use HIFO (highest-cost first).
    """
    sell_d = sell_date or date.today()
    if market_price is None:
        ranked = sorted(available_lots, key=lambda lot: lot.cost_basis_per_share, reverse=True)
        rationale = "HIFO: no market price supplied; use highest-cost-first."
    else:

        def _ranking_key(lot: Lot) -> tuple[int, Decimal]:
            held_days = (sell_d - lot.acquired_at).days
            long_term = held_days >= LONG_TERM_THRESHOLD_DAYS
            # Prefer short-term losses, then long-term losses, then long-term gains.
            unrealized = market_price - lot.cost_basis_per_share
            ranking = (
                0
                if (unrealized < 0 and not long_term)
                else (1 if unrealized < 0 else (2 if long_term else 3))
            )
            return (ranking, lot.cost_basis_per_share * Decimal(-1))

        ranked = sorted(available_lots, key=_ranking_key)
        rationale = (
            "Tax-aware: prefer short-term losses, then long-term losses, then long-term gains."
        )

    selected: list[tuple[str, Decimal]] = []
    remaining = shares_to_sell
    total_basis = Decimal(0)
    for lot in ranked:
        if remaining <= 0:
            break
        take = min(lot.shares, remaining)
        selected.append((lot.lot_id, take))
        total_basis += take * lot.cost_basis_per_share
        remaining -= take
    if remaining > 0:
        raise ValueError(
            f"Insufficient lots: short by {remaining} shares of {shares_to_sell} requested."
        )
    return LotChoice(
        selected=selected,
        total_basis=total_basis,
        total_shares=shares_to_sell,
        rationale=rationale,
    )


# Re-export for the wash-sale window calc.
WASH_SALE_WINDOW = timedelta(days=30)
