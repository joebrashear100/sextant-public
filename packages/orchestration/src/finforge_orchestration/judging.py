"""Build the v2.0 analyst overlay from the LLM judge, with provenance (FF-0146).

Runs the ``JudgmentAnalyst`` over each ticker's facts, persists each judgment to
``agent_runs`` (so every qualitative input is auditable), and assembles the
``Overlay`` the scorer consumes. Only fields the judge actually produced are
included — anything it abstained on falls back to the mechanical default.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from datetime import datetime

from finforge_agents.judge import OVERLAY_FIELDS, JudgmentAnalyst
from finforge_core.enums import Track
from finforge_core.logging import get_logger
from finforge_core.models.facts import Catalyst, Fact
from finforge_core.models.state import TradingStateSnapshot
from finforge_store.db import EvidenceStore
from finforge_store.queries.facts import find_facts_by_ticker
from finforge_store.writers.agents import write_agent_run

from finforge_orchestration.discovery_v2 import Overlay
from finforge_orchestration.tracks import TRACK_CONFIGS, track_for_catalyst_type

logger = get_logger("orchestration.judging")

_DEFAULT_MAX_TICKERS = 12


def _judge_ticker_cap() -> int:
    """Max tickers judged per cycle (``FINFORGE_JUDGE_MAX_TICKERS``, default 12).

    Every judgment is a full LLM call and a discovery sweep can surface dozens
    of candidates; the cap bounds per-cycle cost and latency (ADR-0015). An
    unparseable or non-positive value falls back to the default.
    """
    raw = os.environ.get("FINFORGE_JUDGE_MAX_TICKERS", "")
    if not raw:
        return _DEFAULT_MAX_TICKERS
    try:
        value = int(raw)
    except ValueError:
        logger.warning("judge_cap_invalid", raw=raw, default=_DEFAULT_MAX_TICKERS)
        return _DEFAULT_MAX_TICKERS
    if value < 1:
        logger.warning("judge_cap_invalid", raw=raw, default=_DEFAULT_MAX_TICKERS)
        return _DEFAULT_MAX_TICKERS
    return value


def _track_for_facts(facts: Sequence[Fact]) -> Track:
    """Pick the track from a ticker's most recent binary catalyst (biotech default)."""
    cats = [f for f in facts if isinstance(f, Catalyst) and f.binary]
    if not cats:
        return Track.BIOTECH
    nearest = max(cats, key=lambda c: c.observed_at)
    return track_for_catalyst_type(nearest.catalyst_type) or Track.BIOTECH


def build_overlay_from_judgments(
    store: EvidenceStore,
    tickers: Sequence[str],
    *,
    today: datetime,
    analyst: JudgmentAnalyst | None = None,
    track: Track | None = None,
) -> Overlay:
    """Judge each ticker and return the assembled overlay, persisting provenance.

    Each ticker is judged with the prompt for its own track (inferred from its
    nearest binary catalyst) unless a single ``track`` is forced or an explicit
    ``analyst`` is supplied. Judges are cached per prompt file. At most
    ``FINFORGE_JUDGE_MAX_TICKERS`` (default 12) tickers are judged per call;
    the overflow is logged and dropped, falling back to mechanical defaults.
    """
    cap = _judge_ticker_cap()
    capped = list(tickers)
    if len(capped) > cap:
        dropped = capped[cap:]
        capped = capped[:cap]
        logger.warning("judge_ticker_cap_applied", cap=cap, judged=len(capped), dropped=dropped)
    overlay: Overlay = {}
    judges: dict[str, JudgmentAnalyst] = {}
    failed = 0
    for ticker in capped:
        facts = find_facts_by_ticker(store, ticker, limit=500)
        if analyst is not None:
            judge = analyst
        else:
            resolved = track if track is not None else _track_for_facts(facts)
            prompt_file = TRACK_CONFIGS[resolved].judge_prompt_file
            judge = judges.setdefault(prompt_file, JudgmentAnalyst(prompt_file=prompt_file))
        snapshot = TradingStateSnapshot(
            snapshot_id=f"judge-{ticker}-{today.isoformat()}",
            ticker=ticker,
            as_of=today,
            facts=facts,
        )
        # Fail-soft per ticker: a judge error (a 401 from a missing/expired token,
        # a malformed LLM response, a timeout) degrades that ticker to mechanical
        # scoring. It must never abort the cycle, which runs unattended on cron.
        try:
            result = judge.run(snapshot)
        except Exception as exc:
            failed += 1
            logger.warning("judge_failed", ticker=ticker, error=str(exc))
            continue
        write_agent_run(store, result)
        out = result.output
        overlay[ticker] = {k: out[k] for k in OVERLAY_FIELDS if out.get(k) is not None}
    if failed:
        logger.warning("judge_degraded", failed=failed, judged=len(overlay), of=len(capped))
    return overlay
