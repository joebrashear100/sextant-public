"""CLI smoke tests for the factor sleeve (view factor-tilt + factor-backtest)."""

from __future__ import annotations

from pathlib import Path

from finforge_cli.__main__ import app
from typer.testing import CliRunner

runner = CliRunner()


def test_view_factor_tilt_empty_db(tmp_path: Path) -> None:
    db = tmp_path / "evidence.db"
    result = runner.invoke(app, ["view", "factor-tilt", "--db", str(db)])
    assert result.exit_code == 0, result.stdout
    assert "# Factor tilt" in result.stdout
    assert "No tickers in the survivorship-safe universe" in result.stdout


def test_factor_backtest_empty_db_withholds_stats(tmp_path: Path) -> None:
    db = tmp_path / "evidence.db"
    result = runner.invoke(
        app,
        [
            "factor-backtest",
            "--db",
            str(db),
            "--start",
            "2020-01-01",
            "--end",
            "2020-06-01",
            "--rebalance-days",
            "30",
        ],
    )
    assert result.exit_code == 0, result.stdout
    assert "# Factor-sleeve backtest" in result.stdout
    assert "withheld" in result.stdout  # an empty store never has enough paired periods


def test_factor_backtest_writes_to_file(tmp_path: Path) -> None:
    db = tmp_path / "evidence.db"
    out = tmp_path / "factor_backtest.md"
    result = runner.invoke(
        app,
        [
            "factor-backtest",
            "--db",
            str(db),
            "--start",
            "2020-01-01",
            "--end",
            "2020-04-01",
            "-o",
            str(out),
        ],
    )
    assert result.exit_code == 0, result.stdout
    assert out.exists()
    assert "# Factor-sleeve backtest" in out.read_text(encoding="utf-8")


def test_factor_backtest_end_before_start_errors(tmp_path: Path) -> None:
    db = tmp_path / "evidence.db"
    result = runner.invoke(
        app,
        ["factor-backtest", "--db", str(db), "--start", "2020-06-01", "--end", "2020-01-01"],
    )
    assert result.exit_code != 0
