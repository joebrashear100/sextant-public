"""Learned-prior store layer: migration, writer upsert, query aggregation/read."""

from __future__ import annotations

from finforge_store.db import EvidenceStore
from finforge_store.queries.learned_priors import (
    all_learned_priors,
    learned_prior_for,
    resolved_outcomes_by_catalyst_type,
)
from finforge_store.writers.learned_priors import upsert_learned_prior
from finforge_store.writers.orders import write_order
from finforge_store.writers.outcomes import record_prediction, set_catalyst_resolution

NOW = "2026-07-01T10:00:00+00:00"


def _store(tmp_path) -> EvidenceStore:  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def _seed_resolved(
    store: EvidenceStore,
    order_id: str,
    ticker: str,
    catalyst_type: str | None,
    resolution: str,
) -> None:
    """Persist an order + its prediction, then grade its catalyst resolution."""
    write_order(
        store,
        order_id=order_id,
        client_order_id=f"c-{order_id}",
        broker_order_id=f"b-{order_id}",
        ticker=ticker,
        side="buy",
        notional_usd=1000,
        status="accepted",
        submitted_at=NOW,
    )
    record_prediction(
        store,
        order_id=order_id,
        ticker=ticker,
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
    set_catalyst_resolution(store, order_id=order_id, resolution=resolution, reconciled_at=NOW)


def test_migration_0005_creates_learned_priors_table(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    tables = {
        r["name"]
        for r in store.conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    assert "learned_priors" in tables
    store.close()


def test_migration_0005_is_idempotent(tmp_path) -> None:  # type: ignore[no-untyped-def]
    # Opening the same DB twice re-runs the migration runner; the filename-keyed
    # schema_migrations guard means 0005 is applied exactly once, no error.
    path = tmp_path / "evidence.db"
    EvidenceStore(path).close()
    store = EvidenceStore(path)
    applied = {
        r["version"] for r in store.conn.execute("SELECT version FROM schema_migrations")
    }
    assert "0005_learned_priors.sql" in applied
    store.close()


def test_upsert_and_read_roundtrip(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    upsert_learned_prior(
        store,
        catalyst_type="merger_close",
        n_resolved=12,
        n_favorable=9,
        prior_mean=0.85,
        posterior_p=0.7,
        updated_at=NOW,
    )
    assert learned_prior_for(store, "merger_close") == 0.7
    assert learned_prior_for(store, "pdufa") is None  # unlearned type
    rows = all_learned_priors(store)
    assert len(rows) == 1
    assert rows[0]["catalyst_type"] == "merger_close"
    assert rows[0]["n_favorable"] == 9
    store.close()


def test_upsert_is_idempotent_on_catalyst_type(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    upsert_learned_prior(
        store,
        catalyst_type="pdufa",
        n_resolved=5,
        n_favorable=3,
        prior_mean=0.55,
        posterior_p=0.60,
        updated_at=NOW,
    )
    # Re-publish with a fresh count: the row is replaced, not duplicated.
    upsert_learned_prior(
        store,
        catalyst_type="pdufa",
        n_resolved=10,
        n_favorable=7,
        prior_mean=0.55,
        posterior_p=0.62,
        updated_at="2026-07-02T10:00:00+00:00",
    )
    rows = all_learned_priors(store)
    assert len(rows) == 1
    assert rows[0]["n_resolved"] == 10
    assert rows[0]["posterior_p"] == 0.62
    assert rows[0]["updated_at"] == "2026-07-02T10:00:00+00:00"
    store.close()


def test_resolved_outcomes_by_catalyst_type_counts_and_excludes(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    _seed_resolved(store, "o1", "AAA", "merger_close", "favorable")
    _seed_resolved(store, "o2", "BBB", "merger_close", "favorable")
    _seed_resolved(store, "o3", "CCC", "merger_close", "unfavorable")
    # inconclusive and pending must NOT count toward n_resolved.
    _seed_resolved(store, "o4", "DDD", "merger_close", "inconclusive")
    _seed_resolved(store, "o5", "EEE", "pdufa", "favorable")
    # A NULL catalyst_type outcome is excluded entirely (can't key a prior).
    _seed_resolved(store, "o6", "FFF", None, "favorable")

    grouped = {ct: (n, k) for ct, n, k in resolved_outcomes_by_catalyst_type(store)}
    assert grouped["merger_close"] == (3, 2)  # 2 favorable + 1 unfavorable; inconclusive dropped
    assert grouped["pdufa"] == (1, 1)
    assert None not in grouped
    store.close()
