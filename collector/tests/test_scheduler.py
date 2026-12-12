from __future__ import annotations

from pathlib import Path

from codex_clock_collector.config import CollectorConfig
from codex_clock_collector.scheduler import compute_delay


def config(tmp_path: Path, **overrides) -> CollectorConfig:
    base = dict(
        server_url="http://127.0.0.1:8787",
        upload_token="t" * 32,
        codex_path=None,
        state_dir=tmp_path,
        interval_seconds=600,
        near_reset_seconds=300,
        near_reset_interval_seconds=60,
        refresh_poll_seconds=30,
        app_server_timeout=30.0,
        http_timeout=15.0,
        log_level="INFO",
    )
    base.update(overrides)
    return CollectorConfig(**base)


def payload(resets_at: int | None, updated_at: str = "2026-12-05T00:00:00Z") -> dict:
    return {
        "updated_at": updated_at,
        "windows": {
            "five_hour": {"used_percent": 10, "resets_at": resets_at, "window_minutes": 300},
            "weekly": {"used_percent": 20, "resets_at": None, "window_minutes": 10080},
        },
    }


def test_normal_interval_when_reset_is_far(tmp_path: Path) -> None:
    cfg = config(tmp_path)
    delay = compute_delay(payload(10_000), now_epoch=1_000, failures=0, config=cfg)
    assert delay == 600


def test_wakes_up_at_close_reset_boundary(tmp_path: Path) -> None:
    cfg = config(tmp_path)
    delay = compute_delay(payload(1_400), now_epoch=1_000, failures=0, config=cfg)
    assert delay == 400  # exactly at resets_at, not the next 10-minute tick


def test_polls_every_minute_within_five_minutes(tmp_path: Path) -> None:
    cfg = config(tmp_path)
    delay = compute_delay(payload(1_120), now_epoch=1_000, failures=0, config=cfg)
    assert delay == 60


def test_polls_every_minute_after_reset_without_new_state(tmp_path: Path) -> None:
    cfg = config(tmp_path)
    delay = compute_delay(payload(900), now_epoch=1_000, failures=0, config=cfg)
    assert delay == 60


def test_no_payload_uses_base_interval(tmp_path: Path) -> None:
    cfg = config(tmp_path)
    assert compute_delay(None, now_epoch=1_000, failures=0, config=cfg) == 600


def test_failure_backoff_then_normal_cadence(tmp_path: Path) -> None:
    cfg = config(tmp_path)
    assert compute_delay(payload(None), 1_000, 1, cfg) == 30
    assert compute_delay(payload(None), 1_000, 2, cfg) == 60
    assert compute_delay(payload(None), 1_000, 3, cfg) == 120
    assert compute_delay(payload(None), 1_000, 4, cfg) == 240
    assert compute_delay(payload(None), 1_000, 6, cfg) == 600
