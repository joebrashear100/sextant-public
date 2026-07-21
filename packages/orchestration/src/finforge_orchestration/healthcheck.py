"""Unattended-operation health check — Phase 6: don't rot silently over years.

A 4-year set-and-forget machine fails not by crashing loudly but by going quiet: a
cron stops firing, the judge's OAuth token expires (the known 401), the DB corrupts,
or a feed's shape drifts. `run_healthcheck` is the watchdog that surfaces those
before they cost a silent month of no learning.

Kept PURE and testable: every I/O-bound input (the last-run timestamp read from the
heartbeat file, whether broker creds are present, an optional judge-auth probe
result) is passed IN as a primitive by the CLI, so the check itself only reasons over
the store's integrity and the supplied facts. It returns a structured report the CLI
renders and turns into a nonzero exit + alert when anything critical is unhealthy.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from finforge_core.logging import get_logger
from finforge_store.db import EvidenceStore
from pydantic import BaseModel, ConfigDict, Field

logger = get_logger("orchestration.healthcheck")

# A daily-cron machine that has not run in this long is presumed broken.
DEFAULT_MAX_STALENESS_HOURS = 48.0

# Consecutive autotrade run-days with zero deployable candidates before the
# quiet streak itself is flagged. Quiet is a legitimate steady state for a
# selective system, but a long unbroken drought is indistinguishable from a
# broken funnel (the blindfolded-judge incident ran silent for weeks because
# "0 deployable" was classified as not noteworthy).
DEFAULT_MAX_DROUGHT_RUN_DAYS = 5

# Judge degeneracy: with at least this many judgments in the latest cycle, a
# near-zero spread in p_favorable means the judge is not discriminating.
DEFAULT_MIN_JUDGE_SAMPLE = 5
DEFAULT_MIN_JUDGE_P_SPREAD = 0.05


class HealthCheck(BaseModel):
    """One named check with its verdict."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    ok: bool
    critical: bool  # a failing critical check makes the whole report unhealthy
    detail: str


class HealthReport(BaseModel):
    """The full watchdog verdict."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_at: str
    checks: list[HealthCheck] = Field(default_factory=list)

    @property
    def healthy(self) -> bool:
        """Unhealthy iff any CRITICAL check failed (warnings do not fail the run)."""
        return all(c.ok for c in self.checks if c.critical)

    @property
    def failures(self) -> list[HealthCheck]:
        return [c for c in self.checks if not c.ok]


def _db_integrity(store: EvidenceStore) -> HealthCheck:
    """SQLite's own corruption check - a corrupt store is a hard stop."""
    try:
        row = store.conn.execute("PRAGMA integrity_check").fetchone()
        result = str(row[0]) if row else "no result"
    except Exception as exc:  # a store that cannot even answer is corrupt
        return HealthCheck(name="db_integrity", ok=False, critical=True, detail=str(exc))
    return HealthCheck(
        name="db_integrity",
        ok=result == "ok",
        critical=True,
        detail=result,
    )


def _freshness(now: datetime, last_run: datetime | None, max_staleness_hours: float) -> HealthCheck:
    """Has the cron run recently enough? A silent machine is the main failure mode."""
    if last_run is None:
        return HealthCheck(
            name="cron_freshness",
            ok=False,
            critical=True,
            detail="no heartbeat recorded (cron may never have run)",
        )
    age = now - last_run
    ok = age <= timedelta(hours=max_staleness_hours)
    return HealthCheck(
        name="cron_freshness",
        ok=ok,
        critical=True,
        detail=f"last run {age.total_seconds() / 3600:.1f}h ago (limit {max_staleness_hours:.0f}h)",
    )


def _broker_config(alpaca_env_present: bool) -> HealthCheck:
    """Are broker creds present? Missing = no placement/reconcile (critical)."""
    return HealthCheck(
        name="broker_config",
        ok=alpaca_env_present,
        critical=True,
        detail="ALPACA_API_KEY/SECRET present" if alpaca_env_present else "broker creds missing",
    )


def _judge_auth(judge_ok: bool | None) -> HealthCheck:
    """Judge OAuth reachable? A 401 degrades to mechanical-only (warning, not fatal).

    ``None`` means the probe was skipped (default - it shells out); only a probed
    ``False`` is a warning, since the loop is fail-soft to a missing judge already.
    """
    if judge_ok is None:
        return HealthCheck(
            name="judge_auth", ok=True, critical=False, detail="not probed (pass --check-judge)"
        )
    return HealthCheck(
        name="judge_auth",
        ok=judge_ok,
        critical=False,
        detail="claude -p reachable" if judge_ok else "claude -p 401; run `claude setup-token`",
    )


def _deployable_drought(store: EvidenceStore, max_drought_run_days: int) -> HealthCheck:
    """How many consecutive run-days has the funnel produced zero deployable candidates?

    Counts distinct run-days (not calendar days, so weekends don't inflate the
    streak) from the most recent backwards until a day with any candidate seen.
    A long drought is a warning, not a hard stop: the machine is alive, but the
    output has been vacuous long enough that a human should look.
    """
    try:
        rows = store.conn.execute(
            "SELECT substr(started_at, 1, 10) AS day, MAX(candidates_seen) "
            "FROM autotrade_runs GROUP BY day ORDER BY day DESC LIMIT 30"
        ).fetchall()
    except Exception as exc:
        return HealthCheck(name="deployable_drought", ok=False, critical=False, detail=str(exc))
    if not rows:
        return HealthCheck(
            name="deployable_drought", ok=True, critical=False, detail="no autotrade runs yet"
        )
    streak = 0
    for _, max_seen in rows:
        if int(max_seen or 0) > 0:
            break
        streak += 1
    ok = streak < max_drought_run_days
    return HealthCheck(
        name="deployable_drought",
        ok=ok,
        critical=False,
        detail=(
            f"{streak} consecutive run-day(s) with 0 deployable "
            f"(limit {max_drought_run_days}); funnel may be starved or gates miscalibrated"
            if not ok
            else f"{streak} consecutive run-day(s) with 0 deployable (limit {max_drought_run_days})"
        ),
    )


def _judge_degeneracy(store: EvidenceStore, min_sample: int, min_p_spread: float) -> HealthCheck:
    """Is the judge actually discriminating, or emitting one number for everything?

    Looks at the latest run-day's judge outputs: if there are enough of them and
    the p_favorable spread is (near) zero, the judge is degenerate — evidence-starved,
    prompt-clamped, or auth-broken — and every downstream gate is decorative.
    """
    try:
        rows = store.conn.execute(
            "SELECT CAST(json_extract(output_json, '$.p_favorable') AS REAL) "
            "FROM agent_runs WHERE agent_name = 'judge' "
            "AND substr(started_at, 1, 10) = ("
            "  SELECT MAX(substr(started_at, 1, 10)) FROM agent_runs WHERE agent_name = 'judge'"
            ")"
        ).fetchall()
    except Exception as exc:
        return HealthCheck(name="judge_degeneracy", ok=False, critical=False, detail=str(exc))
    ps = [float(r[0]) for r in rows if r[0] is not None]
    if len(ps) < min_sample:
        return HealthCheck(
            name="judge_degeneracy",
            ok=True,
            critical=False,
            detail=f"only {len(ps)} judgment(s) in latest cycle (min sample {min_sample})",
        )
    spread = max(ps) - min(ps)
    ok = spread >= min_p_spread
    return HealthCheck(
        name="judge_degeneracy",
        ok=ok,
        critical=False,
        detail=(
            f"{len(ps)} judgments, p spread {spread:.3f} "
            + (
                f"< {min_p_spread} — judge is not discriminating (evidence-starved or clamped)"
                if not ok
                else f">= {min_p_spread}"
            )
        ),
    )


def run_healthcheck(
    store: EvidenceStore,
    *,
    now: datetime,
    last_run: datetime | None,
    alpaca_env_present: bool,
    judge_ok: bool | None = None,
    max_staleness_hours: float = DEFAULT_MAX_STALENESS_HOURS,
    max_drought_run_days: int = DEFAULT_MAX_DROUGHT_RUN_DAYS,
    min_judge_sample: int = DEFAULT_MIN_JUDGE_SAMPLE,
    min_judge_p_spread: float = DEFAULT_MIN_JUDGE_P_SPREAD,
) -> HealthReport:
    """Run every watchdog check and return a structured, renderable verdict."""
    checks = [
        _db_integrity(store),
        _freshness(now, last_run, max_staleness_hours),
        _broker_config(alpaca_env_present),
        _judge_auth(judge_ok),
        _deployable_drought(store, max_drought_run_days),
        _judge_degeneracy(store, min_judge_sample, min_judge_p_spread),
    ]
    report = HealthReport(run_at=now.isoformat(), checks=checks)
    logger.info("healthcheck", healthy=report.healthy, failures=len(report.failures))
    return report
