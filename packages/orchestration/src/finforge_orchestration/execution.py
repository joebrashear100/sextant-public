"""Execution plumbing: turn a deployable v2.0 scorecard into a broker order.

Discovery (``discovery_v2``) answers *what* and *how strong*; this module answers
*how much* and *how to act*. It is the seam between the deterministic scoring
engine and a live broker:

1. **Size** - ``plan_entry`` maps a deployable ``AsymmetricScorecard`` to a
   concrete ``OrderIntent``, clamping the rubric's sizing band to the
   single-position cap ($2,000) and a configurable share of account equity. It
   *refuses* to size a card that is not deployable - a non-deployable thesis
   never reaches a broker.
2. **Act** - a ``BrokerAdapter`` (a Protocol; the live Alpaca/paper
   implementation lives outside the deterministic core) submits the intent and
   reports an ``OrderResult`` back.
3. **Exit** - every intent carries the framework's pre-committed ``ExitPlan``
   (scale 50-75% into an approval spike; exit 100% on a rejection/CRL), so the
   exit discipline is fixed *before* entry, never decided in the moment.

Like the rest of the pipeline this module is pure and broker-agnostic: given a
scorecard it yields a typed intent with no I/O, so it replays identically and is
trivially testable against a fake broker.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Literal, Protocol, runtime_checkable

from finforge_scorer.asymmetric import MAX_POSITION_USD, AsymmetricScorecard
from pydantic import BaseModel, ConfigDict, Field

# Never let one binary exceed this share of account equity, even if the rubric
# band would allow more. The $2,000 single-position cap usually binds first, but
# on a small account this concentration cap protects the book.
DEFAULT_EQUITY_CAP_PCT = 0.25  # mirrors "Position <= 25% of Robinhood individual"
POSITION_CAP_USD = int(MAX_POSITION_USD)

OrderSide = Literal["buy", "sell"]
OrderType = Literal["market", "limit"]
TimeInForce = Literal["day", "gtc"]
DeployBand = Literal["full", "half"]


class NotDeployableError(ValueError):
    """Raised when an order is requested for a non-deployable scorecard."""


class ExitPlan(BaseModel):
    """The pre-committed post-catalyst plan, fixed before entry."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    scale_out_low_pct: float = Field(default=0.50, ge=0.0, le=1.0)
    scale_out_high_pct: float = Field(default=0.75, ge=0.0, le=1.0)
    exit_all_on_rejection: bool = True
    note: str = (
        "Approval: sell 50-75% into the initial spike on catalyst day; ride the "
        "remainder to a defined re-evaluation date. Rejection/CRL: exit 100% the "
        "same day - do not average down, the thesis is dead."
    )


class OrderIntent(BaseModel):
    """A concrete, broker-ready order derived from a deployable scorecard."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ticker: str = Field(min_length=1, max_length=10)
    side: OrderSide = "buy"
    notional_usd: int = Field(gt=0, le=POSITION_CAP_USD)
    order_type: OrderType = "market"
    limit_price: Decimal | None = None
    time_in_force: TimeInForce = "day"
    client_order_id: str = Field(min_length=1)
    rubric_points: int = Field(ge=0, le=12)
    deploy_band: DeployBand
    rationale: str
    exit_plan: ExitPlan = Field(default_factory=ExitPlan)


class OrderResult(BaseModel):
    """A broker acknowledgement for a submitted intent."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    client_order_id: str
    broker_order_id: str
    ticker: str
    submitted_notional_usd: int
    status: str  # broker-native: accepted / new / filled / canceled / rejected


@runtime_checkable
class BrokerAdapter(Protocol):
    """The seam to a live broker. Implemented outside the deterministic core."""

    def submit(self, intent: OrderIntent) -> OrderResult: ...


def plan_entry(
    scorecard: AsymmetricScorecard,
    *,
    account_equity_usd: float,
    client_order_id: str,
    equity_cap_pct: float = DEFAULT_EQUITY_CAP_PCT,
    order_type: OrderType = "market",
    limit_price: Decimal | None = None,
) -> OrderIntent:
    """Size a deployable scorecard into a capped ``OrderIntent``.

    Targets the top of the rubric's sizing band, then clamps to (a) the $2,000
    single-position cap and (b) ``equity_cap_pct`` of account equity. Refuses a
    non-deployable card outright - the deployability gate lives in the scorer, and
    this layer must never second-guess it into a position.
    """
    if not scorecard.deployable:
        raise NotDeployableError(
            f"{scorecard.ticker}: scorecard is not deployable "
            f"({scorecard.summary}) - refusing to size an order."
        )
    if account_equity_usd <= 0:
        raise ValueError("account_equity_usd must be positive")
    if order_type == "limit" and limit_price is None:
        raise ValueError("limit_price is required for a limit order")

    equity_cap = int(account_equity_usd * equity_cap_pct)
    notional = min(scorecard.size_high_usd, POSITION_CAP_USD, equity_cap)
    if notional <= 0:
        raise ValueError(f"{scorecard.ticker}: equity cap ${equity_cap:,} leaves no room to size.")

    band: DeployBand = "full" if scorecard.deploy_band == "full" else "half"
    rationale = (
        f"{scorecard.ticker}: {scorecard.total_points}/12 deployable at {band} size; "
        f"band ${scorecard.size_low_usd:,}-${scorecard.size_high_usd:,}, "
        f"sized ${notional:,} (min of ${POSITION_CAP_USD:,} cap / "
        f"{equity_cap_pct:.0%} equity)."
    )
    return OrderIntent(
        ticker=scorecard.ticker,
        side="buy",
        notional_usd=notional,
        order_type=order_type,
        limit_price=limit_price,
        client_order_id=client_order_id,
        rubric_points=scorecard.total_points,
        deploy_band=band,
        rationale=rationale,
    )


def submit_entry(
    scorecard: AsymmetricScorecard,
    broker: BrokerAdapter,
    *,
    account_equity_usd: float,
    client_order_id: str,
    equity_cap_pct: float = DEFAULT_EQUITY_CAP_PCT,
) -> OrderResult:
    """Plan then submit in one step. Non-deployable cards never reach the broker."""
    intent = plan_entry(
        scorecard,
        account_equity_usd=account_equity_usd,
        client_order_id=client_order_id,
        equity_cap_pct=equity_cap_pct,
    )
    return broker.submit(intent)
