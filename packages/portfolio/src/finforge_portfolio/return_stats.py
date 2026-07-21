"""Annualized return statistics: return, volatility, Sharpe ratio, t-stat (ADR-0036).

Generic over any period-return series — not specific to the factor sleeve,
though ``finforge_orchestration.factor_backtest``'s walk-forward loop is its
first caller. Pure, no NumPy/SciPy (same convention as the rest of this
package): mean and stdev computed by hand, and the t-statistic reported is the
raw statistic itself (``mean_excess / (stdev / sqrt(n))``), never converted to
a p-value — that conversion needs a Student's-t CDF this module deliberately
does not implement. Presenting an un-derived p-value would be exactly the kind
of fabricated precision the "don't fabricate rigor" discipline forbids; the
conventional rule of thumb (a t-stat magnitude above roughly 2 suggests
significance at a large sample) is left for the report's reader to apply, not
asserted here as a verdict.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict, Field

# Below this many periods there is no meaningful sample variance (a
# 2-point series has 1 degree of freedom) - the walk-forward backtest's own,
# larger min_periods_required honesty guard withholds the report well before
# this, but this module also refuses to compute a degenerate stat if called
# directly with too short a series.
_MIN_PERIODS_FOR_STATS = 2


class ReturnStats(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    n_periods: int = Field(ge=0)
    mean_period_return_pct: float
    annualized_return_pct: float
    annualized_vol_pct: float | None
    sharpe_ratio: float | None
    t_stat: float | None


def annualized_return_stats(
    returns: Sequence[float],
    *,
    periods_per_year: float,
    risk_free_rate_annual: float = 0.0,
) -> ReturnStats | None:
    """Annualize a period-return series and score it against ``risk_free_rate_annual``.

    ``None`` when fewer than 2 returns are supplied — a single period has no
    dispersion to derive a volatility, Sharpe ratio, or t-stat from. When the
    series has zero variance (every period returned identically), the
    annualized return is still reported but volatility/Sharpe/t-stat are
    ``None`` rather than a divide-by-zero or a fabricated infinite Sharpe.
    """
    n = len(returns)
    if n < _MIN_PERIODS_FOR_STATS:
        return None
    mean = sum(returns) / n
    variance = sum((r - mean) ** 2 for r in returns) / (n - 1)
    stdev = math.sqrt(variance)

    annualized_return = mean * periods_per_year
    annualized_vol = stdev * math.sqrt(periods_per_year) if stdev > 0 else None
    sharpe = (
        (annualized_return - risk_free_rate_annual) / annualized_vol
        if annualized_vol is not None and annualized_vol > 0
        else None
    )

    rf_per_period = risk_free_rate_annual / periods_per_year
    excess_mean = mean - rf_per_period
    t_stat = excess_mean / (stdev / math.sqrt(n)) if stdev > 0 else None

    return ReturnStats(
        n_periods=n,
        mean_period_return_pct=mean,
        annualized_return_pct=annualized_return,
        annualized_vol_pct=annualized_vol,
        sharpe_ratio=sharpe,
        t_stat=t_stat,
    )
