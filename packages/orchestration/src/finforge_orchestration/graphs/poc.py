"""POC graph: the spine end-to-end on one ticker.

Sequence:
  1. ingest      — call finnhub + yfinance + sec providers, persist facts
  2. cross_check — verify finnhub vs yfinance quote agreement
  3. snapshot    — build TradingStateSnapshot from store
  4. score       — run criterion 8 (catalyst-rich) deterministically
  5. fundamentals — run the LLM analyst (fixture-replay in tests)
  6. compose     — produce Recommendation, persist to store

Every step writes to the EvidenceStore and threads correlation_id through logs.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import cast

from finforge_agents.analysts.fundamentals import FundamentalsAnalyst
from finforge_core.cross_check import cross_check
from finforge_core.enums import Recommendation as RecommendationDecision
from finforge_core.logging import get_logger
from finforge_core.models.facts import Quote
from finforge_core.models.scoring import Recommendation
from finforge_core.models.state import TradingStateSnapshot
from finforge_providers.finnhub import FinnhubProvider
from finforge_providers.sec import SECProvider
from finforge_providers.yfinance import YFinanceProvider
from finforge_scorer.aggregate import aggregate_scorecard
from finforge_scorer.criterion_08_catalyst_rich import CatalystRichScorer
from finforge_store.db import EvidenceStore
from finforge_store.queries.facts import find_facts_by_ticker
from finforge_store.writers.agents import write_agent_run
from finforge_store.writers.cross_checks import write_cross_check
from finforge_store.writers.facts import write_fact
from finforge_store.writers.recommendations import write_recommendation
from finforge_store.writers.scoring import write_scorecard_run

from finforge_orchestration.state import OrchestrationState

logger = get_logger("orchestration.graphs.poc")


class POCGraph:
    """End-to-end POC graph. Sequential, no branching."""

    def __init__(
        self,
        store: EvidenceStore,
        *,
        finnhub: FinnhubProvider | None = None,
        yfinance: YFinanceProvider | None = None,
        sec: SECProvider | None = None,
        analyst: FundamentalsAnalyst | None = None,
        today: datetime | None = None,
    ) -> None:
        self._store = store
        self._finnhub = finnhub or FinnhubProvider()
        self._yfinance = yfinance or YFinanceProvider()
        self._sec = sec or SECProvider()
        self._analyst = analyst or FundamentalsAnalyst()
        self._today = today or datetime.now(tz=UTC)

    def run(self, ticker: str, *, correlation_id: str | None = None) -> OrchestrationState:
        state = OrchestrationState(
            correlation_id=correlation_id or str(uuid.uuid4()),
            ticker=ticker.upper(),
        )
        state = self._ingest(state)
        state = self._cross_check(state)
        state = self._score(state)
        state = self._fundamentals(state)
        state = self._compose(state)
        return state

    def _ingest(self, state: OrchestrationState) -> OrchestrationState:
        logger.info("ingest_start", ticker=state.ticker, corr_id=state.correlation_id)
        for provider in (self._finnhub, self._yfinance, self._sec):
            facts = provider.fetch(state.ticker)
            state.facts.extend(facts)
            ids: list[str] = []
            for f in facts:
                result = write_fact(self._store, f, correlation_id=state.correlation_id)
                if result.fact_id is not None:
                    ids.append(result.fact_id)
            state.fact_ids_by_source.setdefault(provider.name, []).extend(ids)
            logger.info(
                "ingest_provider_done",
                provider=provider.name,
                count=len(facts),
                corr_id=state.correlation_id,
            )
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
        snapshot = self._snapshot(state)
        scorer = CatalystRichScorer(today=self._today)
        cs = scorer.score(snapshot)
        state.criterion_scores.append(cs)
        sr = aggregate_scorecard(
            ticker=state.ticker,
            criterion_scores=state.criterion_scores,
            correlation_id=state.correlation_id,
        )
        state.scorecard_run = sr
        write_scorecard_run(self._store, sr)
        logger.info(
            "score_done",
            ticker=state.ticker,
            score=cs.score,
            corr_id=state.correlation_id,
        )
        return state

    def _fundamentals(self, state: OrchestrationState) -> OrchestrationState:
        snapshot = self._snapshot(state)
        result = self._analyst.run(snapshot)
        write_agent_run(self._store, result)
        state.fundamentals_output = result.output
        state.fundamentals_run_id = result.agent_run_id
        return state

    def _compose(self, state: OrchestrationState) -> OrchestrationState:
        if state.scorecard_run is None:
            raise RuntimeError("Scorecard not produced; cannot compose recommendation.")
        score = state.scorecard_run.aggregate_score
        # POC composer: catalyst-rich + acceptable price action -> HOLD with bias.
        decision = RecommendationDecision.HOLD if score >= 0.3 else RecommendationDecision.AVOID
        thesis = (
            cast(str, (state.fundamentals_output or {}).get("headline", ""))
            if state.fundamentals_output
            else ""
        )
        rec = Recommendation(
            recommendation_id=str(uuid.uuid4()),
            ticker=state.ticker,
            decision=decision,
            target_size_pct=None,
            rationale=(thesis or "POC composer (no thesis available)."),
            scorecard_run_id=state.scorecard_run.scorecard_run_id,
            confidence=min(1.0, score + 0.1),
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

    def _snapshot(self, state: OrchestrationState) -> TradingStateSnapshot:
        # Pull fresh from store so the snapshot includes whatever already lived
        # there (idempotent re-runs return the same facts).
        facts = find_facts_by_ticker(self._store, state.ticker, limit=500)
        return TradingStateSnapshot(
            snapshot_id=f"snap-{state.correlation_id}",
            ticker=state.ticker,
            as_of=self._today,
            facts=facts,
            correlation_id=state.correlation_id,
        )


def run_poc(
    ticker: str,
    *,
    store: EvidenceStore,
    correlation_id: str | None = None,
    today: datetime | None = None,
) -> OrchestrationState:
    """Convenience entry-point used by the CLI and integration tests."""
    graph = POCGraph(store=store, today=today)
    return graph.run(ticker, correlation_id=correlation_id)
