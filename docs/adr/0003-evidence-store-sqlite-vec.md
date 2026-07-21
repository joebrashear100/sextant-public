# 0003 — Evidence store: SQLite + sqlite-vec

- **Status:** Accepted
- **Date:** 2026-05-15
- **Decider(s):** sr-architect, tech-lead

## Context

finforge needs a single store that holds:

- Relational facts (quotes, filings, fundamentals, catalysts) with cross-checks across providers.
- Provenance chains (recommendation → scorecard run → criterion scores → facts → API source).
- Vector embeddings for filings + transcripts (RAG for analysts in Phase 3).
- Time-series snapshots (positions, scores, debates, alerts).
- Audit trail (overrides, rule checks, agent runs).

The store is read-heavy (every analyst query, every replay), write-modest (a few thousand rows/day), and must be backable up to a single file (no separate vector DB to coordinate).

## Decision

**SQLite as the primary store, with `sqlite-vec` for vector search.** Single `data/evidence.db` file. WAL mode for concurrent reads during writes. Daily compressed snapshot committed to the repo for DR. Alembic for schema migrations.

## Options considered

1. **SQLite + sqlite-vec (selected).** Single file. Vector + relational in one DB. Zero infra. WAL gives concurrent reads. `cr-sqlite` available later if we need replication. Backup is `cp evidence.db`.
2. **PostgreSQL + pgvector.** Strictly better at scale, but requires a server. Solo dev, no concurrent users. Not justified.
3. **DuckDB.** Excellent analytics, weaker vector story (no native vec ext yet stable), worse for OLTP write patterns.
4. **SQLite + LanceDB (separate).** Two stores to coordinate. Future option if vector volume explodes — sqlite-vec is the documented upgrade path's predecessor.

## Consequences

- Positive:
  - Single file = trivial backup, trivial DR, trivial fixture capture for tests.
  - Local-first: no infrastructure to provision.
  - Pydantic models map cleanly to rows via small wrapper layer.
- Negative:
  - Single-writer at any moment (WAL helps but doesn't lift the limit). Acceptable: our write rate is one cron at a time.
  - sqlite-vec is younger than pgvector; ecosystem thinner. Mitigated: the table schema for vectors is portable (BLOB embedding column); we can swap to LanceDB later by re-exporting.
  - Schema evolution requires alembic discipline.
- Neutral:
  - Phase 4 may want Litestream replication for point-in-time recovery — within reach with this choice.

## Follow-ups

- Story FF-0006: `store/` package + first migration.
- Story FF-0084: `sqlite-vec` integration for filings/transcripts (Phase 3).

## References

- sqlite-vec: https://github.com/asg017/sqlite-vec
- alembic: https://alembic.sqlalchemy.org/
- WAL mode: https://www.sqlite.org/wal.html
