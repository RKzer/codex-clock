from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

from codex_clock_collector.collection import Collector
from codex_clock_collector.config import CollectorConfig
from codex_clock_collector.errors import AppServerError, NotLoggedIn, UploadError
from codex_clock_collector.state import StateStore

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "fake_app_server.py"


class FakeBackend:
    def __init__(self, fail: bool = False):
        self.fail = fail
        self.posts: list[dict[str, Any]] = []

    def post_status(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self.fail:
            raise UploadError("backend down")
        self.posts.append(payload)
        return {"accepted": True, "reason": None, "last_success_at": payload["updated_at"]}

    def read_refresh_state(self) -> dict[str, Any]:
        return {"requested_at": None, "handled_at": None, "pending": False}


def config(tmp_path: Path) -> CollectorConfig:
    return CollectorConfig(
        server_url="http://127.0.0.1:9",
        upload_token="t" * 32,
        codex_path=None,
        state_dir=tmp_path,
        interval_seconds=600,
        near_reset_seconds=300,
        near_reset_interval_seconds=60,
        refresh_poll_seconds=30,
        app_server_timeout=30.0,
        http_timeout=5.0,
        log_level="INFO",
    )


def collector(tmp_path: Path, backend: FakeBackend, mode: str | None = None) -> Collector:
    command = [sys.executable, str(FIXTURE)]
    if mode:
        command += ["--mode", mode]
    return Collector(
        config(tmp_path),
        backend,  # type: ignore[arg-type]
        StateStore(tmp_path),
        command_override=command,
    )


def test_collect_parses_and_uploads(tmp_path: Path) -> None:
    backend = FakeBackend()
    outcome = collector(tmp_path, backend).collect()
    assert outcome.payload["status"] == "valid"
    assert outcome.payload["source"] == "codex_app_server"
    assert outcome.payload["windows"]["five_hour"]["used_percent"] == 35
    assert outcome.payload["windows"]["weekly"]["used_percent"] == 60
    assert outcome.upload["accepted"] is True
    assert len(backend.posts) == 1
    assert backend.posts[0]["meta"]["codex_source"] == "test_override"

    saved = StateStore(tmp_path).last_success_payload()
    assert saved is not None
    assert saved["updated_at"] == outcome.payload["updated_at"]


def test_refresh_handled_at_is_reported(tmp_path: Path) -> None:
    backend = FakeBackend()
    outcome = collector(tmp_path, backend).collect(refresh_handled_at="2026-12-05T06:00:00Z")
    assert outcome.payload["meta"]["refresh_handled_at"] == "2026-12-05T06:00:00Z"
    assert backend.posts[0]["meta"]["refresh_handled_at"] == "2026-12-05T06:00:00Z"


def test_not_logged_in_reports_unavailable(tmp_path: Path) -> None:
    backend = FakeBackend()
    with pytest.raises(NotLoggedIn):
        collector(tmp_path, backend, mode="logged_out").collect()
    assert backend.posts[-1]["status"] == "unavailable"
    assert "not_logged_in" in backend.posts[-1]["meta"]["last_error"]
    state = StateStore(tmp_path).load()
    assert "not_logged_in" in state["last_error"]


def test_app_server_crash_is_reported_with_stderr(tmp_path: Path) -> None:
    backend = FakeBackend()
    with pytest.raises(AppServerError) as excinfo:
        collector(tmp_path, backend, mode="crash").collect()
    assert "exited" in excinfo.value.message or "no response" in excinfo.value.message
    assert "crashed" in (excinfo.value.detail or "")
    assert backend.posts[-1]["status"] == "unavailable"


def test_upload_failure_keeps_last_success(tmp_path: Path) -> None:
    backend = FakeBackend(fail=True)
    with pytest.raises(UploadError):
        collector(tmp_path, backend).collect()
    state = StateStore(tmp_path).load()
    assert state["last_success_payload"] is not None
    assert state["last_error"].startswith("upload:")


def test_refresh_timings_are_reported(tmp_path: Path) -> None:
    backend = FakeBackend()
    outcome = collector(tmp_path, backend).collect(
        refresh_handled_at="2026-12-05T09:00:00Z",
        refresh_request_id="req-abc",
        collector_started_at="2026-12-05T09:00:01.000Z",
    )
    meta = outcome.payload["meta"]
    assert meta["refresh_request_id"] == "req-abc"
    assert meta["collector_started_at"] == "2026-12-05T09:00:01.000Z"
    assert meta["codex_started_at"]
    assert meta["codex_finished_at"]
    assert meta["refresh_handled_at"] == "2026-12-05T09:00:00Z"
    assert backend.posts[0]["meta"]["refresh_request_id"] == "req-abc"
