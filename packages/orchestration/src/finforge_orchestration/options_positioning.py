"""Options-positioning-gated discovery + placement (ADR-0034, Phase E proof-of-concept).

The first new native route added since the meta-generator's L1-L3 layers (the
``Hypothesis`` model, the compiler, the structure-edge learner, BH-FDR
confirmation) were built — proof that a new compile-target family is additive,
not a rewrite. Two structural gates on a hypothesis (``require_iv_rank_extreme``,
``require_unusual_options_volume``) express the same "informed options flow
leaks before the underlying moves" thesis the academic literature on put-call
skew and unusual volume documents; this module is what discovers a ticker
currently exhibiting either signal and, when an active structure's gates match,
places a paper entry in the underlying equity.

**Deliberately scoped narrower than the catalyst path, and this is the honest
line, not a hidden gap:**

- **Trades the equity, not the options contracts.** The signal comes from the
  options market; the position is a plain long in the underlying. This reuses
  every proven safety primitive (the broker, ``OrderIntent``'s $2,000 cap,
  paper-only pinning) with zero new execution-risk surface (margin, assignment,
  multi-leg contracts) — Phase F's execution-realism work is where trading the
  contracts themselves, if ever justified, belongs.
- **Fixed-notional sizing, not scorecard-scaled.** There is no 12-point rubric
  for this route (one would have to be invented from nothing), so entries size
  at a flat, conservative amount clamped to the same $2,000 cap and equity-cap
  percentage every other route respects. ``OrderIntent.rubric_points``/
  ``deploy_band`` are scorecard artifacts that don't apply here; they carry
  honest placeholders (``0`` / ``"half"``) rather than a fabricated score.
- **Shares the catalyst book's kill switch, Monte-Carlo gate, and concurrency
  rail rather than computing its own.** A bespoke risk model for this route
  would need real calibration data that cannot exist yet — this is the FIRST
  run that will ever generate any. Reusing the existing, real, conservative
  gate is honest; inventing a parallel one now would be a fabricated-rigor risk
  the project's own false-positive-avoidance discipline argues against. Once
  enough options-positioning outcomes accrue, a dedicated gate becomes possible
  and should be revisited (see the ADR's Follow-ups).
- **No bespoke exit logic.** Like every other route, an entry is placed and
  ``reconcile.py`` detects the exit generically once the position leaves the
  broker's book (whenever that happens) — deciding *when* to exit is already a
  human checkpoint for every route in this system, not something this module
  introduces or changes.

Grading is realized-PnL-sign at exit (favorable if the closed trade was
profitable beyond the existing resolution threshold, same as every non-catalyst
outcome) via ``reconcile.py``'s now-generalized ``_grade`` — no catalyst date
exists for this route, so that generalization is what makes this route's
outcomes resolvable at all instead of stuck ``inconclusive`` forever.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Protocol, runtime_checkable

from finforge_core.enums import FactKind
from finforge_core.logging import get_logger
from finforge_core.models.facts import FundamentalMetric, OptionsChain
from finforge_store.db import EvidenceStore
from finforge_store.queries.orders import count_open_binary_tickers
from finforge_store.queries.temporal import facts_as_of, universe_as_of
from finforge_store.writers.orders import write_autotrade_run, write_order
from finforge_store.writers.outcomes import record_prediction
from pydantic import BaseModel, ConfigDict, Field

from finforge_orchestration.autotrade import _gate_reason
from finforge_orchestration.autotrade_config import AutotradeConfig
from finforge_orchestration.execution import (
    DEFAULT_EQUITY_CAP_PCT,
    POSITION_CAP_USD,
    OrderIntent,
    OrderResult,
)
from finforge_orchestration.hypothesis_compiler import CompiledStrategy
from finforge_orchestration.hypothesis_runtime import active_options_positioning_hypotheses

logger = get_logger("orchestration.options_positioning")

# Literature-informed starting points, not calibrated against this system's own
# outcomes (none exist yet) — honest starting thresholds, same posture as
# recalibration.py's _PRIOR_MEAN anchors. iv_percentile >= this counts as an
# extreme reading (elevated event-risk pricing); a volume/OI ratio at or above
# this signals fresh positioning rather than existing contracts merely rolling.
# NOTE: iv_percentile is a 0-1 fraction, matching tradier's own emitted scale
# (see MNKD_options_summary.json's ``"iv_percentile": 0.78``) - NOT 0-100.
IV_RANK_EXTREME_THRESHOLD = 0.80
UNUSUAL_VOLUME_RATIO_THRESHOLD = 0.5
_FIXED_NOTIONAL_USD = 1_000  # see module docstring: no rubric exists to scale this


@runtime_checkable
class AccountBroker(Protocol):
    """Same broker seam ``autotrade`` depends on — one shared paper-broker instance."""

    @property
    def dry_run(self) -> bool: ...

    def submit(self, intent: OrderIntent) -> OrderResult: ...

    def get_account_equity(self) -> float: ...


class OptionsSignal(BaseModel):
    """The two options-positioning readings derived for one ticker, as of a moment."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ticker: str
    iv_percentile: float | None
    volume_oi_ratio: float | None

    @property
    def iv_rank_extreme(self) -> bool:
        return self.iv_percentile is not None and self.iv_percentile >= IV_RANK_EXTREME_THRESHOLD

    @property
    def unusual_volume(self) -> bool:
        return (
            self.volume_oi_ratio is not None
            and self.volume_oi_ratio >= UNUSUAL_VOLUME_RATIO_THRESHOLD
        )


class OptionsPositioningCandidate(BaseModel):
    """One ticker matched to the most specific active structure it satisfies."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ticker: str
    hypothesis_id: str
    signal: OptionsSignal
    rationale: str


class OptionsPositioningReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str
    reason: str  # ok | disabled | mc_gate_not_passed | no_active_hypotheses | no_capacity
    candidates_seen: int = 0
    placed: list[OrderResult] = Field(default_factory=list)
    skipped: list[str] = Field(default_factory=list)


def derive_signal_for_ticker(
    store: EvidenceStore, ticker: str, *, as_of: datetime
) -> OptionsSignal:
    """Point-in-time-fair IV-percentile + volume/OI reading for one ticker.

    ``facts_as_of`` returns oldest-first, so the latest ``iv_percentile``
    ``FundamentalMetric`` is the last one matching. For the chain, only the
    contracts sharing the single most recent snapshot instant are pooled — a
    chain has many contracts per snapshot, and mixing an older snapshot's
    contracts into today's aggregate would understate a real volume spike with
    stale open-interest-only rows.
    """
    iv_percentile: float | None = None
    for fact in facts_as_of(store, ticker, as_of, kind=FactKind.FUNDAMENTAL_METRIC.value):
        if isinstance(fact, FundamentalMetric) and fact.metric_name == "iv_percentile":
            iv_percentile = float(fact.metric_value)

    chain_facts = [
        f
        for f in facts_as_of(store, ticker, as_of, kind=FactKind.OPTIONS_CHAIN.value)
        if isinstance(f, OptionsChain)
    ]
    volume_oi_ratio: float | None = None
    if chain_facts:
        latest_ts = max(f.observed_at for f in chain_facts)
        latest_contracts = [f for f in chain_facts if f.observed_at == latest_ts]
        total_volume = sum(c.volume or 0 for c in latest_contracts)
        total_oi = sum(c.open_interest or 0 for c in latest_contracts)
        if total_oi > 0:
            volume_oi_ratio = total_volume / total_oi

    return OptionsSignal(
        ticker=ticker, iv_percentile=iv_percentile, volume_oi_ratio=volume_oi_ratio
    )


def _gates_satisfied(signal: OptionsSignal, hyp: CompiledStrategy) -> bool:
    if hyp.require_iv_rank_extreme and not signal.iv_rank_extreme:
        return False
    return not (hyp.require_unusual_options_volume and not signal.unusual_volume)


def _match_hypothesis(
    signal: OptionsSignal, active: list[CompiledStrategy]
) -> CompiledStrategy | None:
    """Most specific active structure this signal instantiates, or None.

    Mirrors ``autotrade._match_hypothesis``: among gate-satisfying matches, the
    one carrying the most structure features wins, so a doubly-gated structure
    is credited over a bare one when both would fire.
    """
    matches = [hyp for hyp in active if _gates_satisfied(signal, hyp)]
    if not matches:
        return None
    return max(matches, key=lambda h: len(h.structure_features))


def discover_options_positioning_trades(
    store: EvidenceStore, *, today: datetime, active: list[CompiledStrategy]
) -> list[OptionsPositioningCandidate]:
    """Screen the survivorship-safe universe for tickers matching an active structure."""
    candidates: list[OptionsPositioningCandidate] = []
    for ticker in universe_as_of(store, today):
        signal = derive_signal_for_ticker(store, ticker, as_of=today)
        matched = _match_hypothesis(signal, active)
        if matched is None:
            continue
        candidates.append(
            OptionsPositioningCandidate(
                ticker=ticker,
                hypothesis_id=matched.hypothesis_id,
                signal=signal,
                rationale=(
                    f"{ticker}: options-positioning entry - iv_percentile="
                    f"{signal.iv_percentile}, volume/OI={signal.volume_oi_ratio} - "
                    f"structure {matched.hypothesis_id}"
                ),
            )
        )
    return candidates


def _plan_entry(
    candidate: OptionsPositioningCandidate,
    *,
    account_equity_usd: float,
    client_order_id: str,
    equity_cap_pct: float = DEFAULT_EQUITY_CAP_PCT,
) -> OrderIntent:
    """Fixed-notional entry clamped to the same caps every route respects."""
    if account_equity_usd <= 0:
        raise ValueError("account_equity_usd must be positive")
    equity_cap = int(account_equity_usd * equity_cap_pct)
    notional = min(_FIXED_NOTIONAL_USD, POSITION_CAP_USD, equity_cap)
    if notional <= 0:
        raise ValueError(f"{candidate.ticker}: equity cap ${equity_cap:,} leaves no room to size.")
    return OrderIntent(
        ticker=candidate.ticker,
        side="buy",
        notional_usd=notional,
        client_order_id=client_order_id,
        rubric_points=0,  # no scorecard rubric for this route; see module docstring
        deploy_band="half",  # conservative fixed-size default, not a scorecard band
        rationale=candidate.rationale,
    )


def run_options_positioning_cycle(
    store: EvidenceStore,
    broker: AccountBroker,
    *,
    config: AutotradeConfig,
    today: datetime,
    active_hypotheses: list[CompiledStrategy] | None = None,
) -> OptionsPositioningReport:
    """Run exactly one options-positioning cycle. See module docstring for the rails.

    Gated by the SAME kill switch, Monte-Carlo flag, and global concurrency rail
    ``run_autotrade_cycle`` uses (via the shared ``_gate_reason`` and
    ``count_open_binary_tickers``) — arming/disarming trading, or a failed risk
    gate, affects both routes uniformly. A no-op (``reason="no_active_hypotheses"``)
    until ``finforge hypothesize`` has produced at least one options-positioning
    structure.
    """
    run_id = f"options-positioning-{today.isoformat()}"
    started = today.isoformat()

    blocked = _gate_reason(store, config)
    if blocked is not None:
        write_autotrade_run(
            store,
            run_id=run_id,
            started_at=started,
            finished_at=today.isoformat(),
            candidates_seen=0,
            placed=0,
            skipped_json="[]",
            reason=blocked,
            correlation_id=run_id,
        )
        return OptionsPositioningReport(run_id=run_id, reason=blocked)

    active = (
        active_hypotheses
        if active_hypotheses is not None
        else active_options_positioning_hypotheses(store)
    )
    if not active:
        return OptionsPositioningReport(run_id=run_id, reason="no_active_hypotheses")

    candidates = discover_options_positioning_trades(store, today=today, active=active)

    open_count = count_open_binary_tickers(store)
    slots = max(0, config.max_concurrent_binaries - open_count)
    to_place = candidates[:slots]
    skipped = [c.ticker for c in candidates[slots:]]

    placed: list[OrderResult] = []
    equity = broker.get_account_equity()
    for cand in to_place:
        client_order_id = f"options-positioning-{cand.ticker}-{today.isoformat()}"
        intent = _plan_entry(
            cand,
            account_equity_usd=equity,
            client_order_id=client_order_id,
            equity_cap_pct=config.equity_cap_pct,
        )
        result = broker.submit(intent)
        order_id = f"ord-optpos-{cand.ticker}-{today.isoformat()}"
        write_order(
            store,
            order_id=order_id,
            client_order_id=result.client_order_id,
            broker_order_id=result.broker_order_id,
            ticker=cand.ticker,
            side=intent.side,
            notional_usd=intent.notional_usd,
            status=result.status,
            dry_run=broker.dry_run,
            submitted_at=today.isoformat(),
            correlation_id=run_id,
        )
        if not broker.dry_run:
            record_prediction(
                store,
                order_id=order_id,
                ticker=cand.ticker,
                asym_run_id=None,
                predicted_p=None,
                upside_to_target_pct=None,
                downside_to_floor_pct=None,
                predicted_ev_pct=None,
                total_points=None,
                catalyst_type=None,
                catalyst_expected_date=None,
                criteria=[],
                correlation_id=run_id,
                hypothesis_id=cand.hypothesis_id,
            )
        placed.append(result)

    reason = "ok" if to_place else "no_capacity"
    write_autotrade_run(
        store,
        run_id=run_id,
        started_at=started,
        finished_at=today.isoformat(),
        candidates_seen=len(candidates),
        placed=len(placed),
        skipped_json=json.dumps(skipped),
        reason=reason,
        correlation_id=run_id,
    )
    return OptionsPositioningReport(
        run_id=run_id,
        reason=reason,
        candidates_seen=len(candidates),
        placed=placed,
        skipped=skipped,
    )
