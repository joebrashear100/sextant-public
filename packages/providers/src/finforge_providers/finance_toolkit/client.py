"""FinanceToolkit adapter — POC fixture-replay only.

Emits FundamentalMetric facts for derived ratios (current_ratio, quick_ratio,
debt_to_equity, ...) tagged with ``formula_version`` so downstream consumers
can audit the calculation source. Live FinanceToolkit Python-package
invocation is MVP-scoped (FF-0032).

``observed_at`` discipline (ADR-0031): a ratio has no publication date of its
own - it becomes knowable exactly when the underlying financial statement
(10-Q/10-K) it was computed from was filed, same as ``edgar_events``'
``filed_at``. The fixture must carry that source filing date
(``source_filed_at``); ``observed_at`` is stamped from it, never from the
period the ratio describes. A payload without it is malformed - the same
mistake ADR-0031's audit found here originally (stamping the period-end
date) is exactly what this guards against.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal
from importlib.resources import files
from pathlib import Path
from typing import Any

from finforge_core.logging import get_logger
from finforge_core.models.facts import FundamentalMetric, utcnow

from finforge_providers._common import fixture_mode_active

logger = get_logger("providers.finance_toolkit")

_FORMULA_VERSION = "finance-toolkit-1.x"


def _fixture_path(ticker: str, endpoint: str) -> Path:
    base = files("finforge_providers").joinpath("finance_toolkit").joinpath("fixtures")
    return Path(str(base.joinpath(f"{ticker.upper()}_{endpoint}.json")))


class FinanceToolkitProvider:
    """Implements core.protocols.Provider."""

    name = "finance_toolkit"

    def fetch(self, ticker: str) -> list[FundamentalMetric]:
        payload = self._call("ratios", ticker)
        source_filed_at = payload.get("source_filed_at")
        if not source_filed_at:
            raise ValueError(
                f"FinanceToolkit payload for {ticker} missing source_filed_at (the filing "
                "date of the statement these ratios were computed from) - cannot stamp "
                "observed_at without it. See ADR-0031."
            )
        observed_at = datetime.fromisoformat(source_filed_at)
        if observed_at.tzinfo is None:
            observed_at = observed_at.replace(tzinfo=UTC)
        period = payload.get("period", "TTM")
        out: list[FundamentalMetric] = []
        for name, value in payload["ratios"].items():
            out.append(
                FundamentalMetric(
                    ticker=ticker.upper(),
                    source=f"{self.name}:ratios",
                    fetched_at=utcnow(),
                    observed_at=observed_at,
                    metric_name=name,
                    metric_value=Decimal(str(value)),
                    period=period,
                    formula_version=_FORMULA_VERSION,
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
        # Live FinanceToolkit invocation deferred to MVP (FF-0032).
        raise NotImplementedError(
            "Live FinanceToolkit fetch is MVP-scoped; use FINFORGE_FIXTURE_MODE=1 for POC."
        )
