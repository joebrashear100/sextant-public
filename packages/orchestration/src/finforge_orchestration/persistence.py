"""Persistence for v2.0 asymmetric scorecard runs (FF-0141).

Lives in ``orchestration`` rather than ``store`` because it maps a
``finforge_scorer.AsymmetricScorecard`` to rows, and import-linter forbids the
store from importing the scorer. Reads stay in ``finforge_store.queries`` as
plain dicts.
"""

from __future__ import annotations

from datetime import UTC, datetime

from finforge_scorer.asymmetric import AsymmetricScorecard
from finforge_store.db import EvidenceStore


def write_asymmetric_scorecard(
    store: EvidenceStore,
    card: AsymmetricScorecard,
    *,
    run_id: str,
    correlation_id: str | None = None,
    run_at: datetime | None = None,
) -> str:
    """Persist one asymmetric scorecard run and its points/gates. Idempotent on ``run_id``."""
    stamped = (run_at or datetime.now(tz=UTC)).isoformat()
    with store.transaction() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO asymmetric_scorecard_runs "
            "(run_id, ticker, rubric_version, total_points, deployable, deploy_band, "
            " size_low_usd, size_high_usd, filters_passed, disqualified, summary, "
            " run_at, correlation_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                run_id,
                card.ticker,
                card.rubric_version,
                card.total_points,
                1 if card.deployable else 0,
                card.deploy_band,
                card.size_low_usd,
                card.size_high_usd,
                1 if card.filters_passed else 0,
                1 if card.disqualified else 0,
                card.summary,
                stamped,
                correlation_id,
            ),
        )
        conn.execute("DELETE FROM asymmetric_criterion_points WHERE run_id = ?", (run_id,))
        conn.execute("DELETE FROM asymmetric_gates WHERE run_id = ?", (run_id,))
        for cp in card.criteria:
            conn.execute(
                "INSERT INTO asymmetric_criterion_points "
                "(run_id, criterion_id, name, earned, maximum, rationale) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (run_id, cp.criterion_id, cp.name, cp.earned, cp.maximum, cp.rationale),
            )
        gate_groups = (
            ("filter", card.operational_filters),
            ("disqualifier", card.disqualifiers),
        )
        for kind, gates in gate_groups:
            for g in gates:
                conn.execute(
                    "INSERT INTO asymmetric_gates "
                    "(run_id, kind, gate_id, name, triggered, rationale) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (run_id, kind, g.id, g.name, 1 if g.triggered else 0, g.rationale),
                )
    return run_id
