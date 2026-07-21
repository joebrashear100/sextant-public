"""The fully-automatic paper-trading loop (FF-0148).

One cycle: **gate -> discover -> (judge via overlay) -> re-score -> concurrency
rail -> size -> place -> audit.** Every safety rail is enforced here or in the
layers it calls, and nothing is placed unless it survives all of them:

1. **Kill switch + Monte Carlo gate** are checked first; either off -> no-op.
2. **Discovery** yields only ``deployable`` candidates — the v2.0 Stage-3
   disqualifiers and Stage-4 filters live inside ``score_asymmetric`` and cannot
   be bypassed from here.
3. **Concurrency rail**: never exceed ``max_concurrent_binaries`` open positions.
4. **Sizing**: ``plan_entry`` clamps to the $2,000 cap and the equity cap, and
   refuses any non-deployable card.
5. **Placement**: the broker is paper-only and honours dry-run.
6. **Audit**: every order and every cycle is written to the store.

The loop runs *one cycle* per call; repeated scheduling (cron / external timer)
calls it again. There is no in-process daemon, by design — the kill switch and
gate are re-read from the store on every cycle.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Protocol, runtime_checkable

from finforge_core.enums import Track
from finforge_scorer.asymmetric import AsymmetricInputs, score_asymmetric
from finforge_store.db import EvidenceStore
from finforge_store.queries.orders import (
    count_open_binary_tickers,
    get_autotrade_enabled,
    get_mc_gate_passed,
)
from finforge_store.writers.orders import write_autotrade_run, write_order
from pydantic import BaseModel, ConfigDict, Field

from finforge_orchestration.autotrade_config import AutotradeConfig
from finforge_orchestration.discovery_v2 import (
    Overlay,
    _track_of,
    derive_inputs_for_ticker,
    discover_binary_trades_v2,
)
from finforge_orchestration.execution import OrderIntent, OrderResult, plan_entry
from finforge_orchestration.hypothesis_compiler import CompiledStrategy
from finforge_orchestration.order_prediction import record_order_prediction
from finforge_orchestration.tracks import track_for_catalyst_type


@runtime_checkable
class AccountBroker(Protocol):
    """A broker that can place orders and report account equity."""

    @property
    def dry_run(self) -> bool: ...

    def submit(self, intent: OrderIntent) -> OrderResult: ...

    def get_account_equity(self) -> float: ...


class AutotradeReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str
    reason: str  # ok | disabled | mc_gate_not_passed | no_capacity
    candidates_seen: int = 0
    placed: list[OrderResult] = Field(default_factory=list)
    skipped: list[str] = Field(default_factory=list)


def _gate_reason(store: EvidenceStore, config: AutotradeConfig) -> str | None:
    """Return a blocking reason, or None when the cycle may proceed."""
    if not config.enabled or not get_autotrade_enabled(store):
        return "disabled"
    if not get_mc_gate_passed(store):
        return "mc_gate_not_passed"
    return None


def _active_tracks(active: list[CompiledStrategy] | None) -> set[Track] | None:
    """Union of the tracks the active compiled hypotheses target, or None.

    Narrows discovery/judging to the relevant universe when placement is driven by
    a hypothesis population. Types with no track mapping are dropped; an empty
    result falls back to None (screen everything) rather than blocking the cycle.
    """
    if not active:
        return None
    tracks = {
        track
        for hyp in active
        for ct in hyp.catalyst_types
        if (track := track_for_catalyst_type(ct)) is not None
    }
    return tracks or None


def _gates_satisfied(inputs: AsymmetricInputs, hyp: CompiledStrategy) -> bool:
    """Whether a re-scored candidate satisfies one hypothesis's structural gates.

    A hypothesis may require a structural floor, an insider-buy cluster, or primary
    evidence; a candidate lacking a required condition is not an instance of that
    structure. Reads the fields the scorer already derived.
    """
    if hyp.require_structural_floor and inputs.structural_floor_pct is None:
        return False
    if hyp.require_insider_cluster and not inputs.has_alignment_signal:
        return False
    return not (hyp.require_primary_evidence and not inputs.has_primary_evidence)


def _match_hypothesis(
    inputs: AsymmetricInputs,
    catalyst_type: str | None,
    active: list[CompiledStrategy] | None,
) -> str | None:
    """Attribute a placed candidate to the MOST SPECIFIC active structure it instantiates.

    A candidate matches a hypothesis when the hypothesis targets its catalyst type
    and all the hypothesis's structural gates hold for it. Among matches, the one
    with the most structure features wins, so the graded outcome credits back the
    richest structure (e.g. floor-gated merger arb over bare merger arb). Returns
    the winner's ``hypothesis_id``, or None when nothing active claims it.
    """
    if not active or catalyst_type is None:
        return None
    matches = [
        hyp
        for hyp in active
        if catalyst_type in {ct.value for ct in hyp.catalyst_types}
        and _gates_satisfied(inputs, hyp)
    ]
    if not matches:
        return None
    best = max(matches, key=lambda h: len(h.structure_features))
    return best.hypothesis_id


def run_autotrade_cycle(
    store: EvidenceStore,
    broker: AccountBroker,
    *,
    config: AutotradeConfig,
    today: datetime,
    overlay: Overlay | None = None,
    judge: bool = False,
    tracks: set[Track] | None = None,
    active_hypotheses: list[CompiledStrategy] | None = None,
) -> AutotradeReport:
    """Run exactly one autotrade cycle. See module docstring for the rails.

    When ``judge`` is set and no explicit ``overlay`` is given, the LLM judge
    produces the qualitative overlay for the catalyst universe (with provenance)
    before scoring — the autonomous judgment step. ``tracks`` optionally restricts
    discovery (and judging) to those asymmetric-event tracks; ``None`` screens
    every binary catalyst. The concurrency rail stays global across all tracks.

    When ``active_hypotheses`` (compiled meta-generator structures) are given,
    discovery is narrowed to the union of their tracks and every placed order is
    attributed to the most specific structure it instantiates (see
    :func:`_match_hypothesis`) by stamping that ``hypothesis_id`` on the outcome —
    so the structure meta-learner credits the graded result back to the structure
    that produced it. Candidates that match no active structure are still placed
    (they teach catalyst-type priors) but carry no ``hypothesis_id``.
    """
    run_id = f"autotrade-{today.isoformat()}"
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
        return AutotradeReport(run_id=run_id, reason=blocked)

    # An active hypothesis population narrows discovery to the union of its tracks
    # (efficiency); per-candidate attribution below stamps the exact structure.
    effective_tracks = tracks
    hyp_tracks = _active_tracks(active_hypotheses)
    if hyp_tracks is not None:
        effective_tracks = hyp_tracks if tracks is None else (tracks & hyp_tracks)

    if judge and overlay is None:
        # Autonomous judgment: build the qualitative overlay for the catalyst
        # universe via the LLM judge before scoring (lazy import avoids coupling
        # the loop's static imports to the agents package).
        from finforge_orchestration.discovery import _binary_universe  # noqa: PLC0415
        from finforge_orchestration.judging import (  # noqa: PLC0415
            build_overlay_from_judgments,
        )

        universe = _binary_universe(store, today=today.date(), days_ahead=config.days_ahead)
        judged = [
            t
            for t, cat in universe.items()
            if effective_tracks is None or _track_of(cat) in effective_tracks
        ]
        overlay = build_overlay_from_judgments(store, sorted(judged), today=today)

    disc = discover_binary_trades_v2(
        store, today=today, days_ahead=config.days_ahead, overlay=overlay, tracks=effective_tracks
    )
    deployable = disc.deployable

    open_count = count_open_binary_tickers(store)
    slots = max(0, config.max_concurrent_binaries - open_count)
    to_place = deployable[:slots]
    skipped = [c.ticker for c in deployable[slots:]]

    # Capture the market regime once per cycle so every placement records the
    # conditions it was made under (best-effort; "unknown" when macro facts absent).
    from finforge_regime.tag import current_regime  # noqa: PLC0415

    regime_label = current_regime(store, now=today).label

    placed: list[OrderResult] = []
    equity = broker.get_account_equity()
    for cand in to_place:
        # Re-score defensively from facts+overlay (cannot bypass Stage-3/4 gates).
        inputs = derive_inputs_for_ticker(store, cand.ticker, today=today, overlay=overlay)
        card = score_asymmetric(inputs)
        if not card.deployable:  # pragma: no cover - discovery already filtered
            skipped.append(cand.ticker)
            continue
        # Attribute this placement to the most specific active structure it
        # instantiates (or None) so the meta-learner can credit the outcome.
        cat_type = cand.catalyst.catalyst_type if cand.catalyst is not None else None
        hypothesis_id = _match_hypothesis(inputs, cat_type, active_hypotheses)
        client_order_id = f"autotrade-{cand.ticker}-{today.isoformat()}"
        intent = plan_entry(
            card,
            account_equity_usd=equity,
            client_order_id=client_order_id,
            equity_cap_pct=config.equity_cap_pct,
        )
        result = broker.submit(intent)
        order_id = f"ord-{cand.ticker}-{today.isoformat()}"
        asym_run_id = f"asym-{cand.ticker}-{today.isoformat()}"
        write_order(
            store,
            order_id=order_id,
            client_order_id=result.client_order_id,
            broker_order_id=result.broker_order_id,
            ticker=cand.ticker,
            side=intent.side,
            notional_usd=intent.notional_usd,
            status=result.status,
            scorecard_run_id=asym_run_id,
            dry_run=broker.dry_run,
            submitted_at=today.isoformat(),
            correlation_id=run_id,
        )
        if not broker.dry_run:
            # Capture the prediction this order was placed on (the card + inputs
            # were previously discarded here — calibration needs them immutable).
            record_order_prediction(
                store,
                order_id=order_id,
                ticker=cand.ticker,
                asym_run_id=asym_run_id,
                inputs=inputs,
                card=card,
                catalyst=cand.catalyst,
                correlation_id=run_id,
                hypothesis_id=hypothesis_id,
                regime_label=regime_label,
            )
        placed.append(result)

    reason = "ok" if to_place else "no_capacity"
    write_autotrade_run(
        store,
        run_id=run_id,
        started_at=started,
        finished_at=today.isoformat(),
        candidates_seen=len(deployable),
        placed=len(placed),
        skipped_json=json.dumps(skipped),
        reason=reason,
        correlation_id=run_id,
    )
    return AutotradeReport(
        run_id=run_id,
        reason=reason,
        candidates_seen=len(deployable),
        placed=placed,
        skipped=skipped,
    )
