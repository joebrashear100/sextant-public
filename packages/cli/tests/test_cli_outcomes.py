"""CLI smoke tests for the outcome-grading surfaces (reconcile + views)."""

from __future__ import annotations

from pathlib import Path

from finforge_cli.__main__ import app
from finforge_store.db import EvidenceStore
from finforge_store.queries.learned_priors import learned_prior_for
from finforge_store.writers.orders import write_order
from finforge_store.writers.outcomes import record_prediction, set_catalyst_resolution
from typer.testing import CliRunner

runner = CliRunner()


def test_view_outcomes_empty_db(tmp_path: Path) -> None:
    db = tmp_path / "evidence.db"
    result = runner.invoke(app, ["view", "outcomes", "--db", str(db)])
    assert result.exit_code == 0, result.stdout
    assert "No graded orders yet" in result.stdout


def test_view_calibration_empty_db(tmp_path: Path) -> None:
    db = tmp_path / "evidence.db"
    result = runner.invoke(app, ["view", "calibration", "--db", str(db)])
    assert result.exit_code == 0, result.stdout
    assert "Calibration" in result.stdout
    assert "min_sample" in result.stdout  # honesty guard renders its note


def test_view_priors_empty_db(tmp_path: Path) -> None:
    db = tmp_path / "evidence.db"
    result = runner.invoke(app, ["view", "priors", "--db", str(db)])
    assert result.exit_code == 0, result.stdout
    assert "Learned priors" in result.stdout
    assert "No learned priors yet" in result.stdout


def test_reconcile_empty_db_offline(tmp_path: Path) -> None:
    # With nothing awaiting/open/closed, reconcile touches the broker zero times,
    # so this runs offline and must exit clean.
    db = tmp_path / "evidence.db"
    result = runner.invoke(app, ["reconcile", "--db", str(db)])
    assert result.exit_code == 0, result.stdout
    assert "0 filled, 0 voided, 0 closed, 0 graded, 0 error(s)" in result.stdout
    assert "priors — 0 learned" in result.stdout  # recalibration runs, finds nothing


def _seed_resolved_outcome(db: Path, order_id: str, catalyst_type: str, resolution: str) -> None:
    """Persist a graded (closed + resolved) outcome directly, no broker needed."""
    store = EvidenceStore(db)
    write_order(
        store,
        order_id=order_id,
        client_order_id=f"c-{order_id}",
        broker_order_id=f"b-{order_id}",
        ticker=order_id.upper(),
        side="buy",
        notional_usd=1000,
        status="accepted",
        submitted_at="2026-06-01T10:00:00+00:00",
    )
    record_prediction(
        store,
        order_id=order_id,
        ticker=order_id.upper(),
        asym_run_id=None,
        predicted_p=0.85,
        upside_to_target_pct=0.8,
        downside_to_floor_pct=0.5,
        predicted_ev_pct=60.5,
        total_points=8,
        catalyst_type=catalyst_type,
        catalyst_expected_date="2026-09-01",
        criteria=[(1, "p_favorable", 3, 3)],
    )
    set_catalyst_resolution(
        store, order_id=order_id, resolution=resolution, reconciled_at="2026-06-30T00:00:00+00:00"
    )
    store.close()


def test_reconcile_populates_learned_priors(tmp_path: Path) -> None:
    # Fully-automatic loop: seed >= MIN_SAMPLE resolved MERGER_CLOSE outcomes (no
    # open positions, so `reconcile` stays offline), run `finforge reconcile`, and
    # confirm it learned and published a prior with zero extra scheduling.
    db = tmp_path / "evidence.db"
    for i in range(4):
        _seed_resolved_outcome(db, f"mc-fav-{i}", "merger_close", "favorable")
    _seed_resolved_outcome(db, "mc-unf-0", "merger_close", "unfavorable")  # n=5, k=4

    result = runner.invoke(app, ["reconcile", "--db", str(db)])
    assert result.exit_code == 0, result.stdout
    assert "priors — 1 learned" in result.stdout
    assert "prior merger_close:" in result.stdout

    store = EvidenceStore(db)
    assert learned_prior_for(store, "merger_close") is not None
    store.close()
