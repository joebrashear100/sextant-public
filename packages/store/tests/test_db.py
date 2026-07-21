"""Migration runner + connection management."""

from __future__ import annotations

from finforge_store.db import EvidenceStore


def test_migrations_apply_on_open(tmp_path) -> None:  # type: ignore[no-untyped-def]
    s = EvidenceStore(tmp_path / "test.db")
    rows = s.conn.execute("SELECT version FROM schema_migrations").fetchall()
    assert any(r["version"] == "0001_initial.sql" for r in rows)
    s.close()


def test_migrations_idempotent(tmp_path) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "test.db"
    s1 = EvidenceStore(path)
    s1.close()
    s2 = EvidenceStore(path)
    rows = s2.conn.execute("SELECT version FROM schema_migrations").fetchall()
    assert sum(1 for r in rows if r["version"] == "0001_initial.sql") == 1
    s2.close()


def test_facts_table_created(tmp_path) -> None:  # type: ignore[no-untyped-def]
    s = EvidenceStore(tmp_path / "t.db")
    cur = s.conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    tables = {row["name"] for row in cur.fetchall()}
    assert {
        "facts",
        "cross_checks",
        "scorecard_runs",
        "criterion_scores",
        "recommendations",
        "agent_runs",
    } <= tables
    s.close()
