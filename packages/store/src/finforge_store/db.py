"""SQLite evidence store. Connection management + migration runner.

Migrations live in ``migrations/`` as numbered ``NNNN_description.sql`` files.
On open, the store applies any unapplied migration in order. State is tracked
in a ``schema_migrations`` table.

This is a pragmatic POC-grade migration runner. MVP swaps in alembic; the
on-disk schema is the same so migration history is portable.
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from importlib.resources import files
from pathlib import Path

from finforge_core.logging import get_logger

logger = get_logger("store.db")

_DEFAULT_DB_PATH = Path("data/evidence.db")
_MIGRATION_DIR_NAME = "migrations"


class EvidenceStore:
    """Owns one SQLite connection. WAL mode, foreign keys on."""

    def __init__(self, path: str | Path = _DEFAULT_DB_PATH) -> None:
        self._path = Path(path)
        self._lock = threading.Lock()
        if str(self._path) != ":memory:":
            self._path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(
            str(self._path),
            check_same_thread=False,
            detect_types=sqlite3.PARSE_DECLTYPES | sqlite3.PARSE_COLNAMES,
            isolation_level=None,
        )
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        if str(self._path) != ":memory:":
            self._conn.execute("PRAGMA journal_mode = WAL")
        self._migrate()

    @property
    def conn(self) -> sqlite3.Connection:
        return self._conn

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                self._conn.execute("BEGIN")
                yield self._conn
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

    def close(self) -> None:
        self._conn.close()

    def _migrate(self) -> None:
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "  version TEXT PRIMARY KEY,"
            "  applied_at TEXT NOT NULL DEFAULT (datetime('now'))"
            ")"
        )
        applied = {
            row["version"] for row in self._conn.execute("SELECT version FROM schema_migrations")
        }
        migrations = sorted(
            (m for m in self._migration_files() if m.name not in applied),
            key=lambda p: p.name,
        )
        for migration in migrations:
            sql = migration.read_text(encoding="utf-8")
            logger.info("applying_migration", version=migration.name)
            # executescript runs its own implicit COMMIT, so don't wrap it in
            # our explicit BEGIN/COMMIT.
            with self._lock:
                self._conn.executescript(sql)
                self._conn.execute(
                    "INSERT INTO schema_migrations (version) VALUES (?)",
                    (migration.name,),
                )

    def _migration_files(self) -> list[Path]:
        pkg_dir = files("finforge_store").joinpath(_MIGRATION_DIR_NAME)
        return sorted(Path(str(p)) for p in pkg_dir.iterdir() if str(p).endswith(".sql"))


class _SingletonHolder:
    """Wraps the singleton in a class so we can mutate it without the global statement."""

    instance: EvidenceStore | None = None
    lock: threading.Lock = threading.Lock()


def get_store(path: str | Path | None = None) -> EvidenceStore:
    """Process-wide singleton. ``path`` is honoured only on first call."""
    with _SingletonHolder.lock:
        if _SingletonHolder.instance is None:
            _SingletonHolder.instance = EvidenceStore(path or _DEFAULT_DB_PATH)
        return _SingletonHolder.instance


def reset_global_store() -> None:
    """Test helper: drop the singleton so the next ``get_store`` rebuilds."""
    with _SingletonHolder.lock:
        if _SingletonHolder.instance is not None:
            _SingletonHolder.instance.close()
        _SingletonHolder.instance = None
