"""SQLite access layer: connection settings, first-run bootstrap and a safe transaction helper.

Durability: WAL journal + synchronous=FULL, every mutation committed immediately, so a forced
close / power cut never corrupts the file and loses at most the statement in flight.
"""
import sqlite3
from contextlib import contextmanager
from typing import Iterator

from .app_logging import log
from .paths import AppPaths, resource_path


class DatabaseError(Exception):
    """Raised for unrecoverable storage problems (shown to the user as a message box)."""


class Database:
    def __init__(self, paths: AppPaths) -> None:
        self.paths = paths
        self.conn = self._open()

    def _open(self) -> sqlite3.Connection:
        try:
            conn = sqlite3.connect(self.paths.db, isolation_level=None, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = FULL")
            conn.execute("PRAGMA foreign_keys = ON")
            conn.executescript(resource_path("src/core/schema.sql").read_text(encoding="utf-8"))
            return conn
        except (sqlite3.Error, OSError) as exc:
            log.exception("cannot open database")
            raise DatabaseError(f"Cannot open the database: {exc}") from exc

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """BEGIN IMMEDIATE ... COMMIT; any exception => ROLLBACK and re-raise."""
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            yield self.conn
            self.conn.execute("COMMIT")
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise

    def integrity_ok(self) -> bool:
        return self.conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"

    def close(self) -> None:
        try:
            self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")   # fold WAL into main file (clean backups)
        except sqlite3.Error:
            pass
        self.conn.close()

    def reopen(self) -> None:
        self.conn = self._open()
