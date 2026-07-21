"""Prefect flow scaffold (Phase 4 P4-A, FF-0112..FF-0116).

This file is the *target* for the GitHub-Actions-cron → Prefect-Cloud migration.
POC scope: defines the flow-shape using Prefect's @flow decorator if Prefect is
installed, otherwise raises NotImplementedError with a clear message.

Once Prefect is added as a dependency (after Tech Lead ADR), the migration is:
  1. `uv add prefect`
  2. Configure Prefect Cloud workspace + work-pool
  3. `prefect deploy scripts/prefect_flows.py:morning_brief` etc.
  4. Disable the corresponding `.github/workflows/*.yml` cron

Per ADR-0005, we don't add the dep until the trigger fires (Phase 4 P4-A).
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable
from typing import Any

try:
    from prefect import flow, task  # type: ignore[import-not-found]

    _HAS_PREFECT = True
except ImportError:  # pragma: no cover - default state pre-Phase 4
    _HAS_PREFECT = False

    def flow(*args: Any, **kwargs: Any) -> Callable[..., Any]:  # type: ignore[misc]
        def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
            return fn

        return decorator

    def task(*args: Any, **kwargs: Any) -> Callable[..., Any]:  # type: ignore[misc]
        def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
            return fn

        return decorator


def _require_prefect() -> None:
    if not _HAS_PREFECT:
        raise NotImplementedError(
            "Prefect is not installed. Phase 4 P4-A: `uv add prefect` then "
            "configure Prefect Cloud. Until then, the GitHub Actions crons "
            "remain authoritative."
        )


@task
def cli(*args: str) -> int:
    """Run a `finforge` CLI subcommand and return its exit code."""
    cmd = ["uv", "run", "finforge", *args]
    env = {**os.environ, "FINFORGE_FIXTURE_MODE": os.environ.get("FINFORGE_FIXTURE_MODE", "0")}
    proc = subprocess.run(cmd, env=env, check=False)  # noqa: S603 — args are constants
    return proc.returncode


@flow(name="morning_brief")
def morning_brief(tickers: list[str], db: str = "data/evidence.db") -> None:
    """Daily 08:00 ET morning brief: ingest, analyze, regenerate views."""
    _require_prefect()
    for ticker in tickers:
        cli("ingest", ticker, "--db", db)
        cli("analyze", ticker, "--db", db, "--graph", "mvp")
    cli("view", "positions", "--db", db, "-o", "views/positions.md")
    cli("view", "catalysts", "--db", db, "-o", "views/catalysts.md")
    cli("view", "scorecards", "--db", db, "-o", "views/scorecards.md")


@flow(name="alert_check")
def alert_check(tickers: list[str], db: str = "data/evidence.db") -> None:
    """15-min alert evaluation flow."""
    _require_prefect()
    for ticker in tickers:
        cli("ingest", ticker, "--providers", "finnhub,yfinance", "--db", db)
    # Re-analysis of holdings only (no full ingest); scorer + risk alerts.


@flow(name="db_snapshot")
def db_snapshot(db: str = "data/evidence.db") -> None:
    """Daily DB snapshot."""
    _require_prefect()
    subprocess.run(  # noqa: S603
        [sys.executable, "scripts/snapshot_db.py", "--db", db, "--dated"],
        check=True,
    )


if __name__ == "__main__":
    if not _HAS_PREFECT:
        print("Prefect not installed. This file is a scaffold; see header.", file=sys.stderr)
        sys.exit(2)
    print("Available flows: morning_brief, alert_check, db_snapshot")
