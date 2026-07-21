"""MVP graph: full pipeline ingest -> 12-criterion score -> 4 analysts ->
bull/bear -> trader -> risk -> portfolio -> recommendation.

Sequential like the POC graph; LangGraph swap (FF-0053) is the next refactor
when the bull/bear debate becomes multi-round.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from finforge_agents.analysts.fundamentals import FundamentalsAnalyst
from finforge_agents.analysts.news import NewsAnalyst
from finforge_agents.analysts.sentiment import SentimentAnalyst
from finforge_agents.analysts.technical import TechnicalAnalyst
from finforge_agents.portfolio_manager import PortfolioManager
from finforge_agents.researchers.bear import BearResearcher
from finforge_agents.researchers.bull import BullResearcher
from finforge_agents.risk_manager import RiskManager
from finforge_agents.trader import TraderComposer
from finforge_core.cross_check import cross_check
from finforge_core.enums import Recommendation as RecommendationDecision
from finforge_core.logging import get_logger
from finforge_core.models.actions import RuleCheck
from finforge_core.models.facts import Quote
from finforge_core.models.scoring import Recommendation
from finforge_core.models.state import TradingStateSnapshot
from finforge_core.protocols import Provider
from finforge_providers.finnhub import FinnhubProvider
from finforge_providers.sec import SECProvider
from finforge_providers.yfinance import YFinanceProvider
from finforge_scorer.aggregate import aggregate_full_scorecard
from finforge_scorer.asymmetric import AsymmetricScorecard, score_asymmetric
from finforge_store.db import EvidenceStore
from finforge_store.queries.facts import find_facts_by_ticker
from finforge_store.writers.agents import write_agent_run
from finforge_store.writers.cross_checks import write_cross_check
from finforge_store.writers.facts import write_fact
from finforge_store.writers.recommendations import write_recommendation
from finforge_store.writers.scoring import write_scorecard_run

from finforge_orchestration.discovery_v2 import Overlay, derive_inputs_for_ticker
from finforge_orchestration.persistence import write_asymmetric_scorecard
from finforge_orchestration.state import OrchestrationState

logger = get_logger("orchestration.graphs.mvp")

# Default book size used to translate the rubric's dollar sizing band into a
# Recommendation.target_size_pct. Real execution reads live account equity.
DEFAULT_ACCOUNT_EQUITY_USD = 100_000.0


def decision_from_asymmetric(
    card: AsymmetricScorecard,
    *,
    account_equity_usd: float,
) -> tuple[RecommendationDecision, float | None]:
    """Map a v2.0 scorecard to a (decision, target_size_pct) pair.

    The v2.0 rubric is the source of truth (FF-0141): deployability and the
    deploy band drive the decision; the dollar sizing band over account equity
    drives the target size. Non-deployable -> HOLD (clean but below bar) or
    AVOID (filtered out / disqualified).
    """
    if card.deployable:
        size_pct = min(1.0, card.size_high_usd / account_equity_usd)
        decision = (
            RecommendationDecision.STRONG_BUY
            if card.deploy_band == "full"
            else RecommendationDecision.BUY
        )
        return decision, size_pct
    if card.filters_passed and not card.disqualified:
        return RecommendationDecision.HOLD, None
    return RecommendationDecision.AVOID, None


def _persist_rule_check(store: EvidenceStore) -> Any:
    """Closure that persists a RuleCheck — passed to RiskManager."""

    def _writer(rc: RuleCheck) -> None:
        with store.transaction() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO rule_checks "
                "(rule_check_id, rule_id, rule_name, severity, passed, rationale, "
                " overridden, override_id, checked_at, correlation_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    rc.rule_check_id,
                    rc.rule_id,
                    rc.rule_name,
                    str(rc.severity),
                    1 if rc.passed else 0,
                    rc.rationale,
                    1 if rc.overridden else 0,
                    rc.override_id,
                    rc.checked_at.isoformat(),
                    None,
                ),
            )

    return _writer


class MVPGraph:
    """Full MVP pipeline: ingest, score, debate, compose, risk-check, recommend."""

    def __init__(
        self,
        store: EvidenceStore,
        *,
        providers: Sequence[Provider] | None = None,
        today: datetime | None = None,
        overlay: Overlay | None = None,
        account_equity_usd: float = DEFAULT_ACCOUNT_EQUITY_USD,
    ) -> None:
        self._store = store
        self._providers = providers or (
            FinnhubProvider(),
            YFinanceProvider(),
            SECProvider(),
        )
        self._today = today or datetime.now(tz=UTC)
        self._overlay = overlay
        self._account_equity_usd = account_equity_usd
        # Agents — instantiated once, reused per graph run.
        self._analysts = (
            FundamentalsAnalyst(),
            SentimentAnalyst(),
            NewsAnalyst(),
            TechnicalAnalyst(),
        )
        self._bull = BullResearcher()
        self._bear = BearResearcher()
        self._trader = TraderComposer()
        self._risk = RiskManager(persist_check=_persist_rule_check(store))
        self._portfolio = PortfolioManager()

    def run(self, ticker: str, *, correlation_id: str | None = None) -> OrchestrationState:
        state = OrchestrationState(
            correlation_id=correlation_id or str(uuid.uuid4()),
            ticker=ticker.upper(),
        )
        state = self._ingest(state)
        state = self._cross_check(state)
        state = self._score(state)
        state = self._run_analysts(state)
        state = self._debate(state)
        state = self._compose_trader(state)
        state = self._risk_check(state)
        state = self._portfolio_check(state)
        state = self._finalize_recommendation(state)
        return state

    # ---- nodes ----

    def _ingest(self, state: OrchestrationState) -> OrchestrationState:
        logger.info("ingest_start", ticker=state.ticker, corr_id=state.correlation_id)
        for provider in self._providers:
            try:
                facts = provider.fetch(state.ticker)
            except (FileNotFoundError, NotImplementedError) as exc:
                logger.warning(
                    "provider_skipped",
                    provider=provider.name,
                    reason=str(exc),
                )
                continue
            state.facts.extend(facts)
            for f in facts:
                res = write_fact(self._store, f, correlation_id=state.correlation_id)
                if res.fact_id is not None:
                    state.fact_ids_by_source.setdefault(provider.name, []).append(res.fact_id)
        logger.info("ingest_done", facts=len(state.facts), corr_id=state.correlation_id)
        return state

    def _cross_check(self, state: OrchestrationState) -> OrchestrationState:
        finnhub_quotes = [
            f for f in state.facts if isinstance(f, Quote) and f.source.startswith("finnhub:")
        ]
        yf_quotes = [
            f for f in state.facts if isinstance(f, Quote) and f.source.startswith("yfinance:")
        ]
        if finnhub_quotes and yf_quotes:
            cc = cross_check(
                finnhub_quotes[0],
                yf_quotes[0],
                metric_name="price",
                primary_value=finnhub_quotes[0].price,
                secondary_value=yf_quotes[0].price,
            )
            write_cross_check(self._store, cc)
            state.notes.append(
                f"price cross-check: agrees={cc.agrees} delta_pct={cc.delta_pct:.4f}"
            )
        return state

    def _score(self, state: OrchestrationState) -> OrchestrationState:
        snap = self._snapshot(state)
        sr = aggregate_full_scorecard(
            ticker=state.ticker,
            state=snap,
            today=self._today,
        )
        state.scorecard_run = sr
        state.criterion_scores = list(sr.criterion_scores)
        write_scorecard_run(self._store, sr)

        # v2.0 asymmetric scorecard — the source of truth for the decision (FF-0141).
        inputs = derive_inputs_for_ticker(
            self._store, state.ticker, today=self._today, overlay=self._overlay
        )
        card = score_asymmetric(inputs)
        state.asymmetric_scorecard = card
        write_asymmetric_scorecard(
            self._store,
            card,
            run_id=f"asym-{state.correlation_id}",
            correlation_id=state.correlation_id,
            run_at=self._today,
        )
        logger.info(
            "score_done",
            ticker=state.ticker,
            aggregate=sr.aggregate_score,
            asymmetric_points=card.total_points,
            deployable=card.deployable,
            corr_id=state.correlation_id,
        )
        return state

    def _run_analysts(self, state: OrchestrationState) -> OrchestrationState:
        snap = self._snapshot(state)
        analyst_outputs: dict[str, Any] = {}
        for analyst in self._analysts:
            result = analyst.run(snap)
            write_agent_run(self._store, result)
            analyst_outputs[analyst.name] = result.output
            if analyst.name == "fundamentals":
                state.fundamentals_output = result.output
                state.fundamentals_run_id = result.agent_run_id
        # Pass through metadata for the bull/bear nodes.
        state_metadata = self._snapshot(state).metadata
        state_metadata["analyst_outputs"] = analyst_outputs
        # Persist on the state's metadata for downstream snapshot regenerations.
        # (Snapshot is rebuilt per-node, so we stash on OrchestrationState and
        #  re-inject when building the next snapshot.)
        return state.model_copy(update={"notes": [*state.notes, "analysts_complete"]})

    def _debate(self, state: OrchestrationState) -> OrchestrationState:
        snap = self._snapshot_with_metadata(state, _build_analyst_metadata(self._store, state))
        bull_result = self._bull.run(snap)
        write_agent_run(self._store, bull_result)
        bear_snap = self._snapshot_with_metadata(state, _build_analyst_metadata(self._store, state))
        bear_result = self._bear.run(bear_snap)
        write_agent_run(self._store, bear_result)
        state.notes.append("debate_complete")
        return state

    def _compose_trader(self, state: OrchestrationState) -> OrchestrationState:
        if state.scorecard_run is None:
            raise RuntimeError("scorecard missing before trader.")
        meta = _build_analyst_metadata(self._store, state)
        bull_result = _latest_agent_output(self._store, "bull_researcher", state.ticker)
        bear_result = _latest_agent_output(self._store, "bear_researcher", state.ticker)
        meta["bull_case"] = bull_result or {}
        meta["bear_case"] = bear_result or {}
        meta["scorecard_run"] = state.scorecard_run.model_dump(mode="json")
        snap = self._snapshot_with_metadata(state, meta)
        result = self._trader.run(snap)
        write_agent_run(self._store, result)
        return state

    def _risk_check(self, state: OrchestrationState) -> OrchestrationState:
        proposal = _latest_agent_output(self._store, "trader", state.ticker)
        snap = self._snapshot_with_metadata(state, {"trader_proposal": proposal or {}})
        result = self._risk.run(snap)
        write_agent_run(self._store, result)
        return state

    def _portfolio_check(self, state: OrchestrationState) -> OrchestrationState:
        proposal = _latest_agent_output(self._store, "trader", state.ticker)
        snap = self._snapshot_with_metadata(state, {"trader_proposal": proposal or {}})
        result = self._portfolio.run(snap)
        write_agent_run(self._store, result)
        return state

    def _finalize_recommendation(self, state: OrchestrationState) -> OrchestrationState:
        if state.scorecard_run is None or state.asymmetric_scorecard is None:
            raise RuntimeError("scorecard missing at compose.")
        proposal = _latest_agent_output(self._store, "trader", state.ticker) or {}
        # The v2.0 rubric drives the decision + size; the trader supplies the
        # narrative (rationale/invalidation/confidence). (FF-0141)
        decision, size_pct = decision_from_asymmetric(
            state.asymmetric_scorecard, account_equity_usd=self._account_equity_usd
        )
        rationale = proposal.get("rationale") or state.asymmetric_scorecard.summary
        rec = Recommendation(
            recommendation_id=str(uuid.uuid4()),
            ticker=state.ticker,
            decision=decision,
            target_size_pct=size_pct,
            rationale=rationale,
            scorecard_run_id=state.scorecard_run.scorecard_run_id,
            confidence=float(proposal.get("confidence") or 0.5),
            invalidation=proposal.get("invalidation_text") or "",
            issued_at=datetime.now(tz=UTC),
            correlation_id=state.correlation_id,
        )
        write_recommendation(self._store, rec)
        state.recommendation = rec
        logger.info(
            "compose_done",
            ticker=state.ticker,
            decision=str(decision),
            corr_id=state.correlation_id,
        )
        return state

    # ---- helpers ----

    def _snapshot(self, state: OrchestrationState) -> TradingStateSnapshot:
        facts = find_facts_by_ticker(self._store, state.ticker, limit=500)
        return TradingStateSnapshot(
            snapshot_id=f"snap-{state.correlation_id}-{datetime.now(tz=UTC).timestamp()}",
            ticker=state.ticker,
            as_of=self._today,
            facts=facts,
            correlation_id=state.correlation_id,
        )

    def _snapshot_with_metadata(
        self,
        state: OrchestrationState,
        metadata: dict[str, Any],
    ) -> TradingStateSnapshot:
        snap = self._snapshot(state)
        return snap.model_copy(update={"metadata": metadata})


def _build_analyst_metadata(
    store: EvidenceStore,
    state: OrchestrationState,
) -> dict[str, Any]:
    """Reconstruct analyst_outputs map from persisted agent_runs."""
    outputs: dict[str, Any] = {}
    for name in ("fundamentals", "sentiment", "news", "technical"):
        outputs[name] = _latest_agent_output(store, name, state.ticker)
    return {"analyst_outputs": outputs}


def _latest_agent_output(
    store: EvidenceStore,
    agent_name: str,
    ticker: str,
) -> dict[str, Any] | None:
    row = store.conn.execute(
        "SELECT output_json FROM agent_runs WHERE agent_name = ? AND ticker = ? "
        "ORDER BY finished_at DESC LIMIT 1",
        (agent_name, ticker),
    ).fetchone()
    if row is None:
        return None
    import json  # noqa: PLC0415

    return dict(json.loads(row["output_json"]))


def run_mvp(
    ticker: str,
    *,
    store: EvidenceStore,
    correlation_id: str | None = None,
    today: datetime | None = None,
) -> OrchestrationState:
    """Convenience entry-point used by the CLI and integration tests."""
    return MVPGraph(store=store, today=today).run(ticker, correlation_id=correlation_id)
