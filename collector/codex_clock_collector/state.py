"""Local state: last successful snapshot, last attempt, and a single-instance lock."""

from __future__ import annotations

import json
import logging
import os
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .errors import LockError
from .timeutil import now_iso

logger = logging.getLogger("codex_clock.state")

STATE_FILE = "state.json"
LOCK_FILE = "collector.lock"


class StateStore:
    def __init__(self, directory: Path, *, filename: str = STATE_FILE):
        self.directory = directory
        self.path = directory / filename

    def ensure_dir(self) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)

    def load(self) -> dict[str, Any]:
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return {"schema": 1, "last_success_payload": None, "last_error": None}
        except OSError as exc:
            logger.warning("cannot read state file %s: %s", self.path, exc)
            return {"schema": 1, "last_success_payload": None, "last_error": None}
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            logger.warning("state file is corrupt, ignoring: %s", self.path)
            return {"schema": 1, "last_success_payload": None, "last_error": None}
        if not isinstance(data, dict):
            return {"schema": 1, "last_success_payload": None, "last_error": None}
        return data

    def _write(self, data: dict[str, Any]) -> None:
        self.ensure_dir()
        temp = self.path.with_suffix(".json.tmp")
        temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp, self.path)

    def save_success(self, payload: dict[str, Any]) -> None:
        data = self.load()
        data.update(
            {
                "schema": 1,
                "last_success_payload": payload,
                "last_success_saved_at": now_iso(),
                "last_attempt_at": (payload.get("meta") or {}).get("last_attempt_at"),
                "last_error": None,
            }
        )
        self._write(data)

    def record_failure(self, attempted_at: str, error: str) -> None:
        data = self.load()
        data.update({"last_attempt_at": attempted_at, "last_error": error})
        self._write(data)

    def last_success_payload(self) -> dict[str, Any] | None:
        payload = self.load().get("last_success_payload")
        return payload if isinstance(payload, dict) else None


@contextmanager
def single_instance_lock(directory: Path) -> Iterator[None]:
    """Hold an OS-level lock so two collectors can never run concurrently."""
    directory.mkdir(parents=True, exist_ok=True)
    lock_path = directory / LOCK_FILE
    handle = open(lock_path, "a+b")
    try:
        if os.name == "nt":
            import msvcrt

            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise LockError(
                    f"another collector already holds {lock_path}"
                ) from exc
        else:  # pragma: no cover - target platform is Windows
            import fcntl

            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise LockError(f"another collector already holds {lock_path}") from exc
        yield
    finally:
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:  # pragma: no cover
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        handle.close()
