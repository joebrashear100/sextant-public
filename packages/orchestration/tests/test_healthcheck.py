"""Phase 6: the unattended-operation watchdog."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from finforge_orchestration.healthcheck import run_healthcheck
from finforge_store.db import EvidenceStore

NOW = datetime(2026, 7, 3, 12, tzinfo=UTC)


def _store(tmp_path) -> EvidenceStore:  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def _check(report, name):  # type: ignore[no-untyped-def]
    return next(c for c in report.checks if c.name == name)


def test_all_healthy(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    report = run_healthcheck(
        store,
        now=NOW,
        last_run=NOW - timedelta(hours=2),
        alpaca_env_present=True,
    )
    assert report.healthy
    assert _check(report, "db_integrity").ok
    assert _check(report, "cron_freshness").ok
    assert _check(report, "broker_config").ok
    store.close()


def test_missing_heartbeat_is_unhealthy(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    report = run_healthcheck(store, now=NOW, last_run=None, alpaca_env_present=True)
    assert not report.healthy
    assert not _check(report, "cron_freshness").ok
    assert "cron_freshness" in {c.name for c in report.failures}
    store.close()


def test_stale_heartbeat_is_unhealthy(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    report = run_healthcheck(
        store,
        now=NOW,
        last_run=NOW - timedelta(hours=72),  # past the 48h default
        alpaca_env_present=True,
    )
    assert not report.healthy
    assert not _check(report, "cron_freshness").ok
    store.close()


def test_missing_broker_creds_is_unhealthy(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    report = run_healthcheck(
        store,
        now=NOW,
        last_run=NOW - timedelta(hours=1),
        alpaca_env_present=False,
    )
    assert not report.healthy
    assert not _check(report, "broker_config").ok
    store.close()


def test_db_integrity_ok_on_fresh_store(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    report = run_healthcheck(store, now=NOW, last_run=NOW, alpaca_env_present=True)
    assert _check(report, "db_integrity").detail == "ok"
    store.close()


def test_judge_auth_401_is_warning_not_fatal(tmp_path) -> None:  # type: ignore[no-untyped-def]
    # A judge 401 degrades to mechanical-only; it must NOT make the machine unhealthy.
    store = _store(tmp_path)
    report = run_healthcheck(
        store,
        now=NOW,
        last_run=NOW,
        alpaca_env_present=True,
        judge_ok=False,
    )
    assert report.healthy  # still healthy overall
    judge = _check(report, "judge_auth")
    assert not judge.ok
    assert not judge.critical
    store.close()


def test_judge_auth_skipped_by_default(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    report = run_healthcheck(store, now=NOW, last_run=NOW, alpaca_env_present=True)
    assert _check(report, "judge_auth").ok  # not probed -> passes
    store.close()


def _insert_autotrade_run(store, day: str, candidates_seen: int) -> None:  # type: ignore[no-untyped-def]
    with store.transaction() as conn:
        conn.execute(
            "INSERT INTO autotrade_runs (run_id, started_at, candidates_seen, placed, reason) "
            "VALUES (?, ?, ?, 0, 'test')",
            (f"run-{day}-{candidates_seen}", f"{day}T13:45:00+00:00", candidates_seen),
        )


def _insert_judge_run(store, day: str, ticker: str, p: float) -> None:  # type: ignore[no-untyped-def]
    with store.transaction() as conn:
        conn.execute(
            "INSERT INTO agent_runs (agent_run_id, agent_name, ticker, output_json, "
            "started_at, finished_at) VALUES (?, 'judge', ?, ?, ?, ?)",
            (
                f"judge-{day}-{ticker}",
                ticker,
                f'{{"p_favorable": {p}}}',
                f"{day}T13:50:00+00:00",
                f"{day}T13:51:00+00:00",
            ),
        )


def test_deployable_drought_flags_long_quiet_streak(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    for day in ("2026-06-29", "2026-06-30", "2026-07-01", "2026-07-02", "2026-07-03"):
        _insert_autotrade_run(store, day, candidates_seen=0)
    report = run_healthcheck(store, now=NOW, last_run=NOW, alpaca_env_present=True)
    drought = _check(report, "deployable_drought")
    assert not drought.ok
    assert not drought.critical  # a warning, not a hard stop
    assert report.healthy  # overall verdict unchanged
    store.close()


def test_deployable_drought_streak_broken_by_candidates(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    for day in ("2026-06-29", "2026-06-30", "2026-07-01"):
        _insert_autotrade_run(store, day, candidates_seen=0)
    _insert_autotrade_run(store, "2026-07-02", candidates_seen=2)
    _insert_autotrade_run(store, "2026-07-03", candidates_seen=0)
    report = run_healthcheck(store, now=NOW, last_run=NOW, alpaca_env_present=True)
    assert _check(report, "deployable_drought").ok  # streak is only 1
    store.close()


def test_deployable_drought_ok_with_no_runs(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    report = run_healthcheck(store, now=NOW, last_run=NOW, alpaca_env_present=True)
    assert _check(report, "deployable_drought").ok
    store.close()


def test_judge_degeneracy_flags_flat_p(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    for ticker in ("AAA", "BBB", "CCC", "DDD", "EEE"):
        _insert_judge_run(store, "2026-07-03", ticker, p=0.5)
    report = run_healthcheck(store, now=NOW, last_run=NOW, alpaca_env_present=True)
    degen = _check(report, "judge_degeneracy")
    assert not degen.ok
    assert not degen.critical
    store.close()


def test_judge_degeneracy_ok_with_spread(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    for ticker, p in (("AAA", 0.2), ("BBB", 0.5), ("CCC", 0.7), ("DDD", 0.5), ("EEE", 0.35)):
        _insert_judge_run(store, "2026-07-03", ticker, p=p)
    report = run_healthcheck(store, now=NOW, last_run=NOW, alpaca_env_present=True)
    assert _check(report, "judge_degeneracy").ok
    store.close()


def test_judge_degeneracy_withheld_below_min_sample(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    for ticker in ("AAA", "BBB"):
        _insert_judge_run(store, "2026-07-03", ticker, p=0.5)
    report = run_healthcheck(store, now=NOW, last_run=NOW, alpaca_env_present=True)
    assert _check(report, "judge_degeneracy").ok  # too few to call it degenerate
    store.close()
