from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from codex_clock_collector.antigravity import AntigravityCollector, find_agy, parse_agy_usage
from codex_clock_collector.config import CollectorConfig
from codex_clock_collector.errors import AgyNotFound
from codex_clock_collector.scheduler import Scheduler
from codex_clock_collector.state import StateStore


def _make_config(tmp_path: Path) -> CollectorConfig:
    return CollectorConfig(
        server_url="http://127.0.0.1:8787",
        upload_token="u" * 32,
        codex_path=None,
        agy_path=None,
        state_dir=tmp_path / "state",
        interval_seconds=600,
        near_reset_seconds=300,
        near_reset_interval_seconds=60,
        refresh_poll_seconds=30,
        app_server_timeout=10.0,
        http_timeout=5.0,
        log_level="INFO",
    )


class _StubBackend:
    def __init__(self) -> None:
        self.uploads: list[tuple[str, dict]] = []
        self.provider_refreshes: dict[str, dict] = {}

    def post_provider_status(self, provider_id: str, payload: dict) -> dict:
        self.uploads.append((provider_id, payload))
        return {"accepted": True}

    def read_refresh_state(self) -> dict:
        return {"pending": False, "requested_at": None}

    def read_provider_refreshes(self) -> dict:
        return {"providers": self.provider_refreshes}


def test_parse_agy_usage_windows_and_quotas() -> None:
    raw = json.dumps(
        {
            "windows": {
                "five_hour": {"used_percent": 40, "resets_at": 1796455592, "window_minutes": 300},
                "weekly": {"remaining_percent": 75, "resets_at": "2026-12-14T10:00:00Z", "window_minutes": 10080},
            }
        }
    )
    parsed = parse_agy_usage(raw)
    assert parsed.five_hour is not None
    assert parsed.five_hour.used_percent == 40
    assert parsed.weekly is not None
    assert parsed.weekly.used_percent == 25

    list_raw = json.dumps(
        {
            "quotas": [
                {"name": "5h rolling", "remainingFraction": 0.6, "resetTime": 1796455592000},
                {"name": "weekly cap", "usedPercent": 15, "resetsAt": 1796894920},
            ]
        }
    )
    parsed_list = parse_agy_usage(list_raw)
    assert parsed_list.five_hour is not None and parsed_list.five_hour.used_percent == 40
    assert parsed_list.weekly is not None and parsed_list.weekly.used_percent == 15

    real_cli_raw = json.dumps(
        {
            "conversation_id": "",
            "status": "SUCCESS",
            "command": {
                "name": "usage",
                "data": {
                    "groups": [
                        {
                            "name": "Gemini Models",
                            "buckets": [
                                {
                                    "id": "gemini-weekly",
                                    "window": "weekly",
                                    "remaining_fraction": 0.97211945,
                                    "reset_time": "2026-12-17T13:07:13Z",
                                },
                                {
                                    "id": "gemini-5h",
                                    "window": "5h",
                                    "remaining_fraction": 0.93439948,
                                    "reset_time": "2026-12-10T18:07:13Z",
                                },
                            ],
                        },
                        {
                            "name": "Claude and GPT models",
                            "buckets": [
                                {"id": "3p-weekly", "window": "weekly", "remaining_fraction": 1},
                                {"id": "3p-5h", "window": "5h", "remaining_fraction": 1},
                            ],
                        },
                    ]
                },
            },
        }
    )
    parsed_real = parse_agy_usage(real_cli_raw)
    assert parsed_real.five_hour is not None
    assert parsed_real.five_hour.used_percent == 7
    assert parsed_real.five_hour.resets_at == 1796926033
    assert parsed_real.weekly is not None
    assert parsed_real.weekly.used_percent == 3
    assert parsed_real.weekly.resets_at == 1797512833


def test_antigravity_collector_reports_missing_agy_cleanly(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    backend = _StubBackend()
    state = StateStore(cfg.state_dir, filename="antigravity_state.json")

    def missing(_path: Path | None) -> None:
        raise AgyNotFound("missing agy")

    collector = AntigravityCollector(cfg, backend, state, agy_finder=missing)  # type: ignore[arg-type]
    with pytest.raises(AgyNotFound):
        collector.collect()

    assert len(backend.uploads) == 1
    provider_id, payload = backend.uploads[0]
    assert provider_id == "antigravity"
    assert payload["status"] == "unavailable"
    assert "agy_not_found" in payload["meta"]["last_error"]


def test_antigravity_collector_runs_command_override(tmp_path: Path) -> None:
    script = tmp_path / "fake_agy.py"
    script.write_text(
        "import json; print(json.dumps({'windows': {'five_hour': {'used_percent': 30, 'resets_at': 1796455592, 'window_minutes': 300}, 'weekly': {'used_percent': 55, 'resets_at': 1796894920, 'window_minutes': 10080}}}))",
        encoding="utf-8",
    )
    cfg = _make_config(tmp_path)
    backend = _StubBackend()
    state = StateStore(cfg.state_dir, filename="antigravity_state.json")
    collector = AntigravityCollector(
        cfg,
        backend,
        state,
        command_override=[sys.executable, str(script)],
    )
    outcome = collector.collect(refresh_request_id="req-ag-1")
    assert outcome["upload"]["accepted"] is True
    assert backend.uploads[0][1]["windows"]["five_hour"]["used_percent"] == 30


def test_find_agy_rejects_missing_configured_path(tmp_path: Path) -> None:
    with pytest.raises(AgyNotFound):
        find_agy(tmp_path / "does-not-exist.exe")


def test_scheduler_extra_provider_failure_does_not_affect_codex(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    backend = _StubBackend()
    codex_state = StateStore(cfg.state_dir)
    agy_state = StateStore(cfg.state_dir, filename="antigravity_state.json")

    class _OkCodex:
        def collect(self, **_kwargs):
            return type("Outcome", (), {"upload": {"accepted": True}})()

    class _FailAgy:
        state = agy_state

        def collect(self, **_kwargs):
            raise AgyNotFound("missing agy")

    ticks = [0.0, 0.0, 0.0, 1.0]

    def mono() -> float:
        return ticks.pop(0) if ticks else 1.0

    scheduler = Scheduler(
        cfg,
        _OkCodex(),  # type: ignore[arg-type]
        backend,  # type: ignore[arg-type]
        codex_state,
        extra_providers=[("antigravity", _FailAgy())],
        monotonic=mono,
        sleep=lambda _s: None,
    )
    calls = {"n": 0}

    def stop() -> bool:
        calls["n"] += 1
        return calls["n"] > 1

    scheduler.run(stop=stop)
    assert scheduler.failures == 0
    assert scheduler._extra[0].failures == 1
