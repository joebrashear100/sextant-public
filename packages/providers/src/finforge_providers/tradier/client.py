"""Tradier adapter — options summary + full chain (ADR-0033).

Emits two things per ``fetch(ticker)``: the existing ``iv_percentile``
``FundamentalMetric`` summary, and now a full per-contract ``OptionsChain``
snapshot (strikes, expirations, bid/ask, OI, greeks) — the "full options-chain
expansion" this module's docstring used to defer, citing a stale ticket ID
(``FF-0033``) that ``docs/backlog.md`` had long since reassigned to an
unrelated scorer criterion. No live backlog item ever tracked this
specifically; it is simply done as of ADR-0033.

``observed_at`` discipline: a chain snapshot is continuous market data, not a
periodic report — unlike a fundamental ratio, there is no meaningful
publication lag to model; ``observed_at`` is simply the moment the snapshot
was captured, mirroring how ``alpaca_quotes``/``Quote`` facts work. This is
why ``FactKind.OPTIONS_CHAIN`` is intentionally exempt from ADR-0031's
period-end lookahead audit (``finforge_orchestration.audit``), which only
ever scopes to periodic-report kinds (``FUNDAMENTAL_METRIC``).

Live chain integration is honestly deferred, same posture as
``finance_toolkit``'s live path: Tradier's real options-chain endpoint needs a
funded/sandbox account and a schema no fixture can fully stand in for: use
``FINFORGE_FIXTURE_MODE=1`` for POC.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal
from importlib.resources import files
from pathlib import Path
from typing import Any, Literal

from finforge_core.logging import get_logger
from finforge_core.models.facts import FundamentalMetric, OptionsChain, utcnow

from finforge_providers._common import fixture_mode_active

logger = get_logger("providers.tradier")


def _fixture_path(ticker: str, endpoint: str) -> Path:
    base = files("finforge_providers").joinpath("tradier").joinpath("fixtures")
    return Path(str(base.joinpath(f"{ticker.upper()}_{endpoint}.json")))


def _parse_observed_at(raw: str) -> datetime:
    observed_at = datetime.fromisoformat(raw)
    if observed_at.tzinfo is None:
        observed_at = observed_at.replace(tzinfo=UTC)
    return observed_at


def _optional_decimal(value: Any) -> Decimal | None:
    return Decimal(str(value)) if value is not None else None


class TradierProvider:
    """Implements core.protocols.Provider."""

    name = "tradier"

    def fetch(self, ticker: str) -> list[FundamentalMetric | OptionsChain]:
        summary = self._call("options_summary", ticker)
        summary_observed_at = _parse_observed_at(summary["observed_at"])
        out: list[FundamentalMetric | OptionsChain] = [
            FundamentalMetric(
                ticker=ticker.upper(),
                source=f"{self.name}:options_summary",
                fetched_at=utcnow(),
                observed_at=summary_observed_at,
                metric_name="iv_percentile",
                metric_value=Decimal(str(summary["iv_percentile"])),
                period=summary.get("period", "30d"),
            )
        ]

        chain = self._call("options_chain", ticker)
        chain_observed_at = _parse_observed_at(chain["observed_at"])
        for contract in chain["contracts"]:
            option_type: Literal["call", "put"] = contract["option_type"]
            out.append(
                OptionsChain(
                    ticker=ticker.upper(),
                    source=f"{self.name}:options_chain",
                    fetched_at=utcnow(),
                    observed_at=chain_observed_at,
                    expiration=contract["expiration"],
                    strike=Decimal(str(contract["strike"])),
                    option_type=option_type,
                    bid=_optional_decimal(contract.get("bid")),
                    ask=_optional_decimal(contract.get("ask")),
                    last=_optional_decimal(contract.get("last")),
                    volume=contract.get("volume"),
                    open_interest=contract.get("open_interest"),
                    implied_volatility=contract.get("implied_volatility"),
                    delta=contract.get("delta"),
                    gamma=contract.get("gamma"),
                    theta=contract.get("theta"),
                    vega=contract.get("vega"),
                )
            )
        return out

    def _call(self, endpoint: str, ticker: str) -> dict[str, Any]:
        if fixture_mode_active():
            path = _fixture_path(ticker, endpoint)
            if not path.exists():
                raise FileNotFoundError(
                    f"Fixture missing for {ticker} {endpoint}: expected {path}."
                )
            return json.loads(path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]
        # Live Tradier chain integration needs a funded/sandbox account; deferred.
        raise NotImplementedError(
            "Live Tradier fetch needs a funded/sandbox account; use "
            "FINFORGE_FIXTURE_MODE=1 for POC."
        )
