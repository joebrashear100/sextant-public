"""13F institutional-holdings provider (ADR-0033) — quarter-over-quarter position changes.

Emits ``Holding13F`` facts: which institutional filers hold a ticker as of
each 13F-HR reporting quarter, with shares/value/portfolio-pct and a
new/closed flag versus the immediately prior quarter's filing from the same
filer.

``observed_at`` discipline (ADR-0031): a 13F-HR filing's holdings become
knowable when the filing itself was FILED with the SEC (due within 45 days of
quarter-end), never on the ``period_end`` date the holdings describe —
identical reasoning to ``finance_toolkit``'s ``source_filed_at`` fix. The
fixture must carry each filer's own ``filed_at``; a payload without it is
malformed.

Live SEC EDGAR 13F integration (aggregating by CUSIP across all filers for a
given ticker) is honestly deferred — same posture as ``finance_toolkit``'s
live path: it needs a verified CUSIP-to-ticker cross-reference this POC does
not have. Use ``FINFORGE_FIXTURE_MODE=1`` for POC.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from importlib.resources import files
from pathlib import Path
from typing import Any

from finforge_core.logging import get_logger
from finforge_core.models.facts import Holding13F, utcnow

from finforge_providers._common import fixture_mode_active

logger = get_logger("providers.holdings_13f")


def _fixture_path(ticker: str) -> Path:
    base = files("finforge_providers").joinpath("holdings_13f").joinpath("fixtures")
    return Path(str(base.joinpath(f"{ticker.upper()}_filers.json")))


class Holdings13FProvider:
    """Implements core.protocols.Provider."""

    name = "holdings_13f"

    def fetch(self, ticker: str) -> list[Holding13F]:
        payload = self._call(ticker)
        out: list[Holding13F] = []
        for entry in payload["filers"]:
            filed_at = entry.get("filed_at")
            if not filed_at:
                raise ValueError(
                    f"holdings_13f payload for {ticker} filer {entry.get('filer_cik')} "
                    "missing filed_at (the 13F-HR's own filing date) - cannot stamp "
                    "observed_at without it. See ADR-0031."
                )
            observed_at = datetime.fromisoformat(filed_at)
            if observed_at.tzinfo is None:
                observed_at = observed_at.replace(tzinfo=UTC)
            out.append(
                Holding13F(
                    ticker=ticker.upper(),
                    source=f"{self.name}:filers",
                    fetched_at=utcnow(),
                    observed_at=observed_at,
                    filer_cik=entry["filer_cik"],
                    filer_name=entry["filer_name"],
                    shares_held=entry["shares_held"],
                    value_usd=Decimal(str(entry["value_usd"])),
                    pct_of_portfolio=entry.get("pct_of_portfolio"),
                    period_end=date.fromisoformat(entry["period_end"]),
                    is_new_position=entry.get("is_new_position", False),
                    is_closed_position=entry.get("is_closed_position", False),
                )
            )
        logger.info("holdings_13f_fetch", ticker=ticker.upper(), n_filers=len(out))
        return out

    def _call(self, ticker: str) -> dict[str, Any]:
        if fixture_mode_active():
            path = _fixture_path(ticker)
            if not path.exists():
                raise FileNotFoundError(f"Fixture missing for {ticker} 13F filers: {path}.")
            return json.loads(path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]
        # Live cross-filer CUSIP aggregation deferred; needs a verified CUSIP<->ticker source.
        raise NotImplementedError(
            "Live 13F aggregation needs a verified CUSIP-to-ticker source; use "
            "FINFORGE_FIXTURE_MODE=1 for POC."
        )
