"""CLI smoke tests using typer's CliRunner."""

from __future__ import annotations

import json
from pathlib import Path

from finforge_cli.__main__ import app
from finforge_store.db import EvidenceStore
from typer.testing import CliRunner

runner = CliRunner()


def test_version() -> None:
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert "finforge" in result.stdout


def test_diagnose() -> None:
    result = runner.invoke(app, ["diagnose"])
    assert result.exit_code == 0
    assert "OK" in result.stdout


def test_analyze_end_to_end(tmp_path: Path) -> None:
    db = tmp_path / "evidence.db"
    result = runner.invoke(app, ["analyze", "MNKD", "--db", str(db)])
    assert result.exit_code == 0, result.stdout
    assert "Decision:" in result.stdout
    assert "Aggregate score:" in result.stdout
    assert db.exists()


def test_analyze_then_trace(tmp_path: Path) -> None:
    db = tmp_path / "evidence.db"
    analyze = runner.invoke(app, ["analyze", "MNKD", "--db", str(db)])
    assert analyze.exit_code == 0, analyze.stdout
    rec_line = next(line for line in analyze.stdout.splitlines() if line.startswith("Rec ID:"))
    rec_id = rec_line.split(":", 1)[1].strip()
    trace = runner.invoke(app, ["trace", rec_id, "--db", str(db)])
    assert trace.exit_code == 0, trace.stdout
    assert "# Provenance" in trace.stdout
    assert "MNKD" in trace.stdout


def test_view_positions(tmp_path: Path) -> None:
    db = tmp_path / "evidence.db"
    runner.invoke(app, ["analyze", "MNKD", "--db", str(db)])
    result = runner.invoke(app, ["view", "positions", "--db", str(db)])
    assert result.exit_code == 0
    assert "# Positions" in result.stdout
    assert "MNKD" in result.stdout


def test_view_to_file(tmp_path: Path) -> None:
    db = tmp_path / "evidence.db"
    runner.invoke(app, ["analyze", "MNKD", "--db", str(db)])
    out = tmp_path / "positions.md"
    result = runner.invoke(app, ["view", "positions", "--db", str(db), "-o", str(out)])
    assert result.exit_code == 0
    assert out.exists()
    assert "# Positions" in out.read_text(encoding="utf-8")


def test_view_unknown_name(tmp_path: Path) -> None:
    db = tmp_path / "evidence.db"
    result = runner.invoke(app, ["view", "nonsense", "--db", str(db)])
    assert result.exit_code == 2


def test_correlation_id_propagation(tmp_path: Path) -> None:
    db = tmp_path / "evidence.db"
    result = runner.invoke(
        app,
        ["analyze", "MNKD", "--db", str(db), "--correlation-id", "tracer-abc"],
    )
    assert result.exit_code == 0
    assert "tracer-abc" in result.stdout


def test_autotrade_enable_disable(tmp_path: Path) -> None:
    db = tmp_path / "evidence.db"
    enabled = runner.invoke(app, ["autotrade", "--db", str(db), "--enable"])
    assert enabled.exit_code == 0
    assert "ENABLED" in enabled.stdout
    disabled = runner.invoke(app, ["autotrade", "--db", str(db), "--disable"])
    assert disabled.exit_code == 0
    assert "kill switch" in disabled.stdout.lower()


def test_autotrade_dry_run_blocked_until_gate(tmp_path: Path) -> None:
    db = tmp_path / "evidence.db"
    runner.invoke(app, ["autotrade", "--db", str(db), "--enable"])
    # Enabled but the Monte Carlo gate has not passed -> no placement, dry-run.
    result = runner.invoke(app, ["autotrade", "--db", str(db), "--dry-run"])
    assert result.exit_code == 0
    assert "mc_gate_not_passed" in result.stdout


_DEPLOY_JUDGMENTS = {
    "AAA": {
        "p_favorable": 0.92,
        "structural_floor_pct": 0.45,
        "mispricing_source": "unrelated",
        "catalyst_days_out": 120,
        "avg_dollar_volume": 50000000.0,
        "has_independent_precedent": True,
        "has_primary_evidence": True,
        "has_secondary_evidence": True,
        "has_institutional_tailwind": True,
        "has_alignment_signal": True,
        "kelly_fraction": 0.6,
    }
}


def test_execute_refuses_non_deployable(tmp_path: Path) -> None:
    db = tmp_path / "evidence.db"
    result = runner.invoke(app, ["execute", "AAA", "--db", str(db)])
    assert result.exit_code == 0
    assert "NOT deployable" in result.stdout


def test_execute_dry_run_with_judgments(tmp_path: Path) -> None:
    db = tmp_path / "evidence.db"
    jf = tmp_path / "judgments.json"
    jf.write_text(json.dumps(_DEPLOY_JUDGMENTS), encoding="utf-8")
    result = runner.invoke(
        app, ["execute", "AAA", "--db", str(db), "--judgments", str(jf), "--dry-run"]
    )
    assert result.exit_code == 0
    assert "12/12 deployable" in result.stdout
    assert "not submitted" in result.stdout
    # nothing was placed
    store = EvidenceStore(db)
    n = store.conn.execute("SELECT COUNT(*) AS c FROM orders").fetchone()["c"]
    store.close()
    assert n == 0


def test_refresh_universe_widens_store_offline(tmp_path: Path) -> None:
    db = tmp_path / "evidence.db"
    # index_inclusion is a fully fixture-gated scraper (no stray network call).
    result = runner.invoke(app, ["refresh-universe", "--db", str(db), "--track", "index_inclusion"])
    assert result.exit_code == 0, result.stdout
    assert "written" in result.stdout
    store = EvidenceStore(db)
    n = store.conn.execute("SELECT COUNT(*) AS c FROM facts WHERE kind = 'catalyst'").fetchone()[
        "c"
    ]
    store.close()
    assert n > 0  # the scraper fixtures wrote real catalysts


def test_autopilot_noop_when_kill_switch_off(tmp_path: Path) -> None:
    db = tmp_path / "evidence.db"
    result = runner.invoke(
        app, ["autopilot", "--db", str(db), "--no-refresh", "--dry-run", "--no-alert"]
    )
    assert result.exit_code == 0, result.stdout
    assert "disabled" in result.stdout
    assert "0 placed" in result.stdout
    assert "kill switch OFF" in result.stdout
    # nothing was placed
    store = EvidenceStore(db)
    n = store.conn.execute("SELECT COUNT(*) AS c FROM orders").fetchone()["c"]
    store.close()
    assert n == 0


def test_autopilot_writes_brief_artifact(tmp_path: Path) -> None:
    db = tmp_path / "evidence.db"
    out = tmp_path / "views" / "candidates.md"
    result = runner.invoke(
        app,
        ["autopilot", "--db", str(db), "--no-refresh", "--dry-run", "--no-alert", "-o", str(out)],
    )
    assert result.exit_code == 0, result.stdout
    assert out.exists()
    brief = out.read_text(encoding="utf-8")
    assert "autopilot brief" in brief
    assert "Monte-Carlo gate" in brief


def test_discover_v2_json_is_machine_readable(tmp_path: Path) -> None:
    db = tmp_path / "evidence.db"
    out = tmp_path / "report.json"
    # Seed a multi-track demo universe, then emit the v2 report as JSON.
    runner.invoke(app, ["seed-demo", "--db", str(db)])
    result = runner.invoke(
        app,
        [
            "discover",
            "--db",
            str(db),
            "--rubric",
            "v2",
            "--json",
            "--include-existing",
            "-o",
            str(out),
        ],
    )
    assert result.exit_code == 0, result.stdout
    parsed = json.loads(out.read_text(encoding="utf-8"))
    assert "candidates" in parsed
    assert "universe_size" in parsed
