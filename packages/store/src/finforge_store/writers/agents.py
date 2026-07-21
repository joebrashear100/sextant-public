"""Agent run writer."""

from __future__ import annotations

import json

from finforge_core.models.agents import AgentResult

from finforge_store.db import EvidenceStore


def write_agent_run(store: EvidenceStore, result: AgentResult) -> None:
    with store.transaction() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO agent_runs "
            "(agent_run_id, agent_name, ticker, output_json, prompt_version, model_name, "
            " input_tokens, output_tokens, cost_usd, latency_ms, correlation_id, "
            " started_at, finished_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                result.agent_run_id,
                result.agent_name,
                result.ticker,
                json.dumps(result.output, sort_keys=True, separators=(",", ":")),
                result.prompt_version,
                result.model_name,
                result.input_tokens,
                result.output_tokens,
                str(result.cost_usd) if result.cost_usd is not None else None,
                result.latency_ms,
                result.correlation_id,
                result.started_at.isoformat(),
                result.finished_at.isoformat(),
            ),
        )
        conn.execute(
            "DELETE FROM agent_run_evidence WHERE agent_run_id = ?",
            (result.agent_run_id,),
        )
        for fid in result.evidence_fact_ids:
            conn.execute(
                "INSERT OR IGNORE INTO agent_run_evidence (agent_run_id, fact_id) VALUES (?, ?)",
                (result.agent_run_id, fid),
            )
