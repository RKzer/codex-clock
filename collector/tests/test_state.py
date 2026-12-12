from __future__ import annotations

from pathlib import Path

import pytest

from codex_clock_collector.errors import LockError
from codex_clock_collector.state import StateStore, single_instance_lock


def test_state_round_trip(tmp_path: Path) -> None:
    store = StateStore(tmp_path)
    payload = {"updated_at": "2026-12-05T06:00:00Z", "windows": {"five_hour": None, "weekly": None}}
    store.save_success(payload)
    loaded = store.load()
    assert loaded["last_success_payload"] == payload
    assert loaded["last_error"] is None


def test_failure_keeps_last_success(tmp_path: Path) -> None:
    store = StateStore(tmp_path)
    payload = {"updated_at": "2026-12-05T06:00:00Z"}
    store.save_success(payload)
    store.record_failure("2026-12-05T06:10:00Z", "app_server: boom")
    loaded = store.load()
    assert loaded["last_success_payload"] == payload
    assert loaded["last_error"] == "app_server: boom"
    assert loaded["last_attempt_at"] == "2026-12-05T06:10:00Z"


def test_single_instance_lock(tmp_path: Path) -> None:
    with single_instance_lock(tmp_path):
        with pytest.raises(LockError):
            with single_instance_lock(tmp_path):
                pass
    with single_instance_lock(tmp_path):
        pass


def test_corrupt_state_is_ignored(tmp_path: Path) -> None:
    store = StateStore(tmp_path)
    store.ensure_dir()
    (tmp_path / "state.json").write_text("{not json", encoding="utf-8")
    assert store.load()["last_success_payload"] is None
