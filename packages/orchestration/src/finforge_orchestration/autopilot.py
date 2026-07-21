"""Full-auto paper-trading driver: widen the funnel, gate on risk, then place.

The autotrade *cycle* (`run_autotrade_cycle`) only screens catalysts already in
the store and only places when two switches are on: the **kill switch** and the
**Monte Carlo go-live gate**. Nothing computed the gate, and nothing widened the
universe — so on its own the cycle places nothing.

`run_autopilot` is the missing driver the scheduler runs each cycle:

1. **Widen** — `refresh_catalyst_universe` pulls cross-issuer catalysts from the
   live connectors into the store (fail-soft).
2. **Discover** — the unchanged v2.0 screen (≥7/12, Stage-3/4 filters) yields the
   deployable set; an optional LLM-judge overlay is built once and reused.
3. **Risk-gate** — build Monte-Carlo specs from that deployable set, simulate, and
   set ``mc_gate_passed`` to whether it clears EV>0 / ruin≤5% *even under the
   P-haircut stress*. This is automatic — no human in the loop.
4. **Place** — run one autotrade cycle against the paper broker. The cycle still
   ANDs in the **kill switch**, which autopilot deliberately **never flips**: a
   human arms it once (`finforge autotrade --enable`); until then this is an
   honest no-op that reports how many trades *would* have placed.
5. **Place (options-positioning)** — since ADR-0034, a second cycle screens for
   options-positioning-gated structures and places against the SAME broker,
   kill switch, Monte-Carlo flag, and global concurrency rail as step 4 (no
   separate risk model — see ``options_positioning``'s module docstring for why
   that is a deliberate, honest scope line rather than a gap).

Every existing rail ($2k cap, ≤2 concurrent, paper-only broker, full audit) holds
unchanged — autopilot only orchestrates them.
"""

from __future__ import annotations

from datetime import datetime

from finforge_backtest.montecarlo import (
    MonteCarloReport,
    TradeSpec,
    passes_go_live_gate,
    simulate_strategy,
)
from finforge_core.enums import Track
from finforge_core.logging import get_logger
from finforge_core.models.facts import (
    AnalystAction,
    FundamentalMetric,
    InsiderTransaction,
    NewsItem,
    Quote,
)
from finforge_providers.alpaca_quotes import AlpacaQuotesProvider
from finforge_providers.analyst_actions import AnalystActionsProvider
from finforge_providers.fundamentals import FundamentalsProvider
from finforge_providers.insider_transactions import InsiderTransactionsProvider
from finforge_providers.news_sentiment import NewsSentimentProvider
from finforge_store.db import EvidenceStore
from finforge_store.queries.orders import get_autotrade_enabled
from finforge_store.writers.facts import write_fact
from finforge_store.writers.orders import set_autotrade_state
from pydantic import BaseModel, ConfigDict

from finforge_orchestration.autotrade import AutotradeReport, run_autotrade_cycle
from finforge_orchestration.autotrade_config import AutotradeConfig
from finforge_orchestration.brokers.alpaca import AlpacaBroker
from finforge_orchestration.discovery import _binary_universe
from finforge_orchestration.discovery_v2 import (
    AsymmetricCandidate,
    Overlay,
    _track_of,
    derive_inputs_for_ticker,
    discover_binary_trades_v2,
)
from finforge_orchestration.hypothesis_runtime import (
    active_catalyst_hypotheses,
    active_options_positioning_hypotheses,
)
from finforge_orchestration.ingestion import RefreshReport, refresh_catalyst_universe
from finforge_orchestration.options_positioning import (
    OptionsPositioningReport,
    run_options_positioning_cycle,
)

logger = get_logger("orchestration.autopilot")

# Bound the per-cycle live-evidence pull so a large catalyst universe cannot fan
# out into hundreds of yfinance calls in one autopilot run.
_EVIDENCE_TICKER_CAP = 40


class AutopilotReport(BaseModel):
    """End-to-end outcome of one autopilot cycle."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    generated_at: datetime
    refresh: RefreshReport | None
    deployable: int
    mc_gate_passed: bool
    ev_per_trade_pct: float | None = None
    risk_of_ruin: float | None = None
    kill_switch_enabled: bool
    autotrade: AutotradeReport
    options_positioning: OptionsPositioningReport | None = None
    evidence_ingested: int = 0


def _ingest_evidence(
    store: EvidenceStore,
    *,
    today: datetime,
    days_ahead: int,
    cap: int = _EVIDENCE_TICKER_CAP,
) -> int:
    """Ingest a live quote + fundamentals + insider Form 4s per universe ticker.

    Uses the same idempotent ``write_fact`` path the ``ingest`` CLI uses so the
    structural floor (cash/share ÷ price), the liquidity picture, and the
    management-alignment signal (criterion 9, from filed insider buys) can be
    earned from hard data at score time. The quote comes from Alpaca's IEX feed
    (``AlpacaQuotesProvider`` — already paid, reliable) rather than yfinance;
    fundamentals still come from ``FundamentalsProvider`` (yfinance). Fail-soft
    per ticker: a dead provider call is logged and skipped, never aborting the
    cycle. Capped at ``cap`` tickers per cycle (logged when the universe exceeds
    it). Returns the count of net-new facts written.
    """
    universe = _binary_universe(store, today=today.date(), days_ahead=days_ahead)
    tickers = sorted(universe)
    if len(tickers) > cap:
        logger.info("autopilot_evidence_capped", universe=len(tickers), cap=cap)
        tickers = tickers[:cap]

    quote_provider = AlpacaQuotesProvider()
    fundamentals_provider = FundamentalsProvider()
    insider_provider = InsiderTransactionsProvider()
    news_provider = NewsSentimentProvider()
    analyst_provider = AnalystActionsProvider()
    correlation_id = f"autopilot-evidence-{today.isoformat()}"
    written = 0
    for ticker in tickers:
        try:
            facts: list[
                Quote | FundamentalMetric | InsiderTransaction | NewsItem | AnalystAction
            ] = [
                *quote_provider.fetch(ticker),
                *fundamentals_provider.fetch(ticker),
                *insider_provider.fetch(ticker),
                # Richer signal (Phase 5): news + analyst actions feed the judge's
                # mispricing/tailwind criteria. Fail-soft + env-gated live endpoints.
                *news_provider.fetch(ticker),
                *analyst_provider.fetch(ticker),
            ]
        except Exception as exc:  # providers are best-effort; never abort the cycle
            logger.warning("autopilot_evidence_failed", ticker=ticker, error=str(exc))
            continue
        for fact in facts:
            res = write_fact(store, fact, correlation_id=correlation_id)
            if res.outcome == "written":
                written += 1
    logger.info("autopilot_evidence_ingested", tickers=len(tickers), written=written)
    return written


def _seed_for(today: datetime) -> int:
    """Deterministic per-day simulation seed (same day → same gate decision)."""
    return int(today.strftime("%Y%m%d"))


def _trade_specs(
    store: EvidenceStore,
    candidates: list[AsymmetricCandidate],
    *,
    today: datetime,
    overlay: Overlay | None,
) -> list[TradeSpec]:
    """Build Monte-Carlo specs from the deployable cards, skipping ill-defined ones."""
    specs: list[TradeSpec] = []
    for cand in candidates:
        inp = derive_inputs_for_ticker(store, cand.ticker, today=today, overlay=overlay)
        up = inp.upside_to_target_pct
        dn = inp.downside_to_floor_pct
        notional = cand.scorecard.size_high_usd
        if up is None or up <= 0.0 or dn is None or dn <= 0.0 or notional <= 0:
            logger.info("autopilot_spec_skipped", ticker=cand.ticker)
            continue
        specs.append(
            TradeSpec(
                ticker=cand.ticker,
                p_favorable=inp.p_favorable,
                upside_to_target_pct=up,
                downside_to_floor_pct=dn,
                notional_usd=float(notional),
            )
        )
    return specs


def run_autopilot(
    store: EvidenceStore,
    *,
    today: datetime,
    dry_run: bool = True,
    tracks: set[Track] | None = None,
    judge: bool = False,
    days_ahead: int = 180,
    max_concurrent: int = 2,
    limit_per_endpoint: int = 50,
    refresh: bool = True,
) -> AutopilotReport:
    """Run one full autopilot cycle. See the module docstring for the four stages.

    ``dry_run`` controls the broker (default: place nothing). ``tracks`` restricts
    to specific asymmetric-event tracks (``None`` = all). ``judge`` builds the LLM
    qualitative overlay once and reuses it for both the risk gate and placement.
    ``refresh=False`` skips the live universe pull (useful offline / in tests).
    """
    # 1. Widen the funnel from the live connectors, then ingest per-ticker live
    #    evidence (quote + fundamentals) so the floor can be earned from hard data.
    refresh_report: RefreshReport | None = None
    evidence_ingested = 0
    if refresh:
        refresh_report = refresh_catalyst_universe(
            store, today=today, tracks=tracks, limit_per_endpoint=limit_per_endpoint
        )
        evidence_ingested = _ingest_evidence(store, today=today, days_ahead=days_ahead)

    # 2. Build the judge overlay once (reused by the gate and the placing cycle).
    overlay: Overlay | None = None
    if judge:
        from finforge_orchestration.judging import build_overlay_from_judgments  # noqa: PLC0415

        universe = _binary_universe(store, today=today.date(), days_ahead=days_ahead)
        judged = [t for t, cat in universe.items() if tracks is None or _track_of(cat) in tracks]
        overlay = build_overlay_from_judgments(store, sorted(judged), today=today)

    # 3. Discover the deployable set under the unchanged v2.0 screen.
    disc = discover_binary_trades_v2(
        store, today=today, days_ahead=days_ahead, overlay=overlay, tracks=tracks
    )
    deployable = disc.deployable

    # 4. Risk gate: simulate the deployable set and set the MC flag automatically.
    specs = _trade_specs(store, deployable, today=today, overlay=overlay)
    mc: MonteCarloReport | None = simulate_strategy(specs, seed=_seed_for(today)) if specs else None
    gate_passed = passes_go_live_gate(mc) if mc is not None else False
    set_autotrade_state(store, mc_gate_passed=gate_passed, updated_at=today.isoformat())
    logger.info(
        "autopilot_mc_gate",
        deployable=len(deployable),
        specs=len(specs),
        passed=gate_passed,
    )

    # 5. Place via the cycle — kill switch (never auto-flipped) + gate enforced inside.
    #    Attribute each placement to the active generated structure it instantiates
    #    (populated by the separate `finforge hypothesize` cron), closing the meta
    #    loop: placed -> graded (reconcile) -> structure edge learned.
    config = AutotradeConfig(
        enabled=True,
        dry_run=dry_run,
        max_concurrent_binaries=max_concurrent,
        days_ahead=days_ahead,
    )
    broker = AlpacaBroker(dry_run=dry_run)
    cycle = run_autotrade_cycle(
        store,
        broker,
        config=config,
        today=today,
        overlay=overlay,
        judge=False,  # overlay already built above
        tracks=tracks,
        active_hypotheses=active_catalyst_hypotheses(store),
    )

    # 6. Options-positioning cycle (ADR-0034) - same broker, same kill switch /
    #    MC gate / concurrency rail as step 5, deliberately no separate risk
    #    model (see options_positioning's module docstring).
    options_cycle = run_options_positioning_cycle(
        store,
        broker,
        config=config,
        today=today,
        active_hypotheses=active_options_positioning_hypotheses(store),
    )

    return AutopilotReport(
        generated_at=today,
        refresh=refresh_report,
        deployable=len(deployable),
        mc_gate_passed=gate_passed,
        ev_per_trade_pct=mc.ev_per_trade_pct if mc is not None else None,
        risk_of_ruin=mc.risk_of_ruin if mc is not None else None,
        kill_switch_enabled=get_autotrade_enabled(store),
        autotrade=cycle,
        options_positioning=options_cycle,
        evidence_ingested=evidence_ingested,
    )
