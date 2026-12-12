"""SQLite persistence for the latest quota snapshots.

There is exactly one snapshot row per tracked AI provider, by design: the
product only ever shows the latest state, never a history.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS status_snapshot (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    payload TEXT,
    updated_at TEXT,
    received_at TEXT,
    last_attempt_at TEXT,
    last_error TEXT,
    last_error_at TEXT,
    refresh_requested_at TEXT,
    refresh_handled_at TEXT,
    refresh_request_id TEXT,
    refresh_received_at TEXT,
    refresh_collector_started_at TEXT,
    refresh_codex_started_at TEXT,
    refresh_codex_finished_at TEXT,
    refresh_sqlite_committed_at TEXT,
    collector_seen_at TEXT
);

CREATE TABLE IF NOT EXISTS provider_snapshots (
    provider_id TEXT PRIMARY KEY,
    payload TEXT,
    updated_at TEXT,
    received_at TEXT,
    last_attempt_at TEXT,
    last_error TEXT,
    last_error_at TEXT,
    refresh_requested_at TEXT,
    refresh_handled_at TEXT,
    refresh_request_id TEXT,
    refresh_received_at TEXT,
    refresh_collector_started_at TEXT,
    refresh_codex_started_at TEXT,
    refresh_codex_finished_at TEXT,
    refresh_sqlite_committed_at TEXT
);

INSERT OR IGNORE INTO status_snapshot (id) VALUES (1);
"""


class StorageError(RuntimeError):
    """Database failure with the concrete path attached for diagnosis."""


class Database:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(self.path, timeout=10)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=10000")
            try:
                yield conn
                conn.commit()
            finally:
                conn.close()
        except sqlite3.Error as exc:
            raise StorageError(f"sqlite error at {self.path}: {exc}") from exc

    def initialize(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA)
            existing = {row[1] for row in conn.execute("PRAGMA table_info(status_snapshot)")}
            for column in (
                "refresh_request_id",
                "refresh_received_at",
                "refresh_collector_started_at",
                "refresh_codex_started_at",
                "refresh_codex_finished_at",
                "refresh_sqlite_committed_at",
                "collector_seen_at",
            ):
                if column not in existing:
                    conn.execute(f"ALTER TABLE status_snapshot ADD COLUMN {column} TEXT")

    # -- shared snapshot helpers -------------------------------------------
    @staticmethod
    def _row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        data = dict(row)
        data["payload"] = json.loads(data["payload"]) if data["payload"] else None
        return data

    def _snapshot_where(self, provider_id: str | None) -> tuple[str, str, tuple[Any, ...]]:
        if provider_id is None:
            return "status_snapshot", "id = 1", ()
        return "provider_snapshots", "provider_id = ?", (provider_id,)

    def _ensure_provider_row(self, conn: sqlite3.Connection, provider_id: str) -> None:
        conn.execute(
            "INSERT OR IGNORE INTO provider_snapshots (provider_id) VALUES (?)",
            (provider_id,),
        )

    def get_snapshot(self, provider_id: str | None = None) -> dict[str, Any] | None:
        table, where, params = self._snapshot_where(provider_id)
        with self._connect() as conn:
            row = conn.execute(f"SELECT * FROM {table} WHERE {where}", params).fetchone()
        return self._row_to_dict(row)

    def save_snapshot(
        self,
        payload: dict[str, Any],
        updated_at: str,
        received_at: str,
        *,
        provider_id: str | None = None,
    ) -> None:
        table, where, params = self._snapshot_where(provider_id)
        with self._connect() as conn:
            if provider_id is not None:
                self._ensure_provider_row(conn, provider_id)
            conn.execute(
                f"""
                UPDATE {table}
                   SET payload = ?, updated_at = ?, received_at = ?
                 WHERE {where}
                """,
                (json.dumps(payload, ensure_ascii=False), updated_at, received_at, *params),
            )

    def record_snapshot_attempt(
        self,
        attempted_at: str,
        error: str | None,
        *,
        provider_id: str | None = None,
    ) -> None:
        table, where, params = self._snapshot_where(provider_id)
        with self._connect() as conn:
            if provider_id is not None:
                self._ensure_provider_row(conn, provider_id)
            conn.execute(
                f"""
                UPDATE {table}
                   SET last_attempt_at = ?,
                       last_error = ?,
                       last_error_at = CASE WHEN ? IS NULL THEN last_error_at ELSE ? END
                 WHERE {where}
                """,
                (attempted_at, error, error, attempted_at, *params),
            )

    def request_snapshot_refresh(
        self,
        requested_at: str,
        request_id: str | None = None,
        received_at: str | None = None,
        *,
        provider_id: str | None = None,
    ) -> None:
        table, where, params = self._snapshot_where(provider_id)
        with self._connect() as conn:
            if provider_id is not None:
                self._ensure_provider_row(conn, provider_id)
            conn.execute(
                f"""
                UPDATE {table}
                   SET refresh_requested_at = ?,
                       refresh_handled_at = NULL,
                       refresh_request_id = ?,
                       refresh_received_at = ?,
                       refresh_collector_started_at = NULL,
                       refresh_codex_started_at = NULL,
                       refresh_codex_finished_at = NULL,
                       refresh_sqlite_committed_at = NULL
                 WHERE {where}
                """,
                (requested_at, request_id, received_at, *params),
            )

    def mark_snapshot_refresh_handled(
        self,
        handled_at: str,
        *,
        request_id: str | None = None,
        collector_started_at: str | None = None,
        codex_started_at: str | None = None,
        codex_finished_at: str | None = None,
        committed_at: str | None = None,
        provider_id: str | None = None,
    ) -> None:
        table, where, params = self._snapshot_where(provider_id)
        with self._connect() as conn:
            if provider_id is not None:
                self._ensure_provider_row(conn, provider_id)
            conn.execute(
                f"""
                UPDATE {table}
                   SET refresh_handled_at = ?,
                       refresh_request_id = COALESCE(?, refresh_request_id),
                       refresh_collector_started_at = COALESCE(?, refresh_collector_started_at),
                       refresh_codex_started_at = COALESCE(?, refresh_codex_started_at),
                       refresh_codex_finished_at = COALESCE(?, refresh_codex_finished_at),
                       refresh_sqlite_committed_at = COALESCE(?, refresh_sqlite_committed_at)
                 WHERE {where}
                """,
                (
                    handled_at,
                    request_id,
                    collector_started_at,
                    codex_started_at,
                    codex_finished_at,
                    committed_at,
                    *params,
                ),
            )

    # -- quota snapshot ----------------------------------------------------
    def get_status(self) -> dict[str, Any] | None:
        return self.get_snapshot(None)

    def save_status(self, payload: dict[str, Any], updated_at: str, received_at: str) -> None:
        self.save_snapshot(payload, updated_at, received_at, provider_id=None)

    def record_attempt(self, attempted_at: str, error: str | None) -> None:
        self.record_snapshot_attempt(attempted_at, error, provider_id=None)

    # -- remote refresh flag ----------------------------------------------
    def request_refresh(self, requested_at: str, request_id: str | None = None, received_at: str | None = None) -> None:
        self.request_snapshot_refresh(requested_at, request_id, received_at, provider_id=None)

    def mark_collector_seen(self, seen_at: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE status_snapshot SET collector_seen_at = ? WHERE id = 1",
                (seen_at,),
            )

    def mark_refresh_handled(
        self,
        handled_at: str,
        *,
        request_id: str | None = None,
        collector_started_at: str | None = None,
        codex_started_at: str | None = None,
        codex_finished_at: str | None = None,
        committed_at: str | None = None,
    ) -> None:
        self.mark_snapshot_refresh_handled(
            handled_at,
            request_id=request_id,
            collector_started_at=collector_started_at,
            codex_started_at=codex_started_at,
            codex_finished_at=codex_finished_at,
            committed_at=committed_at,
            provider_id=None,
        )

    # -- provider snapshots ------------------------------------------------
    def get_provider_status(self, provider_id: str) -> dict[str, Any] | None:
        return self.get_snapshot(provider_id)

    def list_provider_statuses(self) -> dict[str, dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM provider_snapshots").fetchall()
        result: dict[str, dict[str, Any]] = {}
        for row in rows:
            item = self._row_to_dict(row)
            if item is not None:
                result[str(item["provider_id"])] = item
        return result
