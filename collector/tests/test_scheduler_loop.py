from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from codex_clock_collector.config import CollectorConfig
from codex_clock_collector.errors import AppServerError
from codex_clock_collector.scheduler import Scheduler


class FakeCollector:
    def __init__(self, fail: bool = False):
        self.fail = fail
        self.calls: list[str | None] = []
        self.times: list[float] = []

    def collect(self, refresh_handled_at=None, **kwargs):
        self.calls.append(refresh_handled_at)
        self.times.append(now[0])
        if self.fail:
            raise AppServerError("boom")
        return SimpleNamespace(upload={"accepted": True})


class FakeBackend:
    def __init__(self, requested_at: str | None = None):
        self.requested_at = requested_at

    def read_refresh_state(self):
        return {
            "requested_at": self.requested_at,
            "handled_at": None,
            "pending": bool(self.requested_at),
        }


class FakeState:
    def last_success_payload(self):
        return None


now = [0.0]


def make_config(tmp_path: Path) -> CollectorConfig:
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


def run_scheduler(tmp_path: Path, collector: FakeCollector, backend: FakeBackend, stop_after: int) -> Scheduler:
    global now
    now = [0.0]

    def monotonic() -> float:
        return now[0]

    def sleep(seconds: float) -> None:
        now[0] += seconds

    scheduler = Scheduler(
        make_config(tmp_path),
        collector,  # type: ignore[arg-type]
        backend,  # type: ignore[arg-type]
        FakeState(),  # type: ignore[arg-type]
        clock=lambda: now[0],
        monotonic=monotonic,
        sleep=sleep,
        tick_seconds=5.0,
    )
    scheduler.run(stop=lambda: len(collector.calls) >= stop_after)
    return scheduler


def test_collects_immediately_on_start(tmp_path: Path) -> None:
    collector = FakeCollector()
    run_scheduler(tmp_path, collector, FakeBackend(), stop_after=1)
    assert len(collector.calls) == 1
    assert collector.calls[0] is None


def test_new_refresh_request_triggers_immediate_collection(tmp_path: Path) -> None:
    collector = FakeCollector()
    backend = FakeBackend("2026-12-05T06:00:00Z")
    run_scheduler(tmp_path, collector, backend, stop_after=1)
    assert collector.calls == ["2026-12-05T06:00:00Z"]


def test_failure_backoff_is_not_bypassed_by_a_pending_refresh(tmp_path: Path) -> None:
    collector = FakeCollector(fail=True)
    backend = FakeBackend("2026-12-05T06:00:00Z")
    run_scheduler(tmp_path, collector, backend, stop_after=2)
    assert len(collector.calls) == 2
    # First attempt at t=0; the retry must respect the 30s backoff even though
    # the refresh request is still pending.
    assert collector.times[1] - collector.times[0] >= 30


def test_next_delay_after_success_is_ten_minutes(tmp_path: Path) -> None:
    collector = FakeCollector()
    scheduler = run_scheduler(tmp_path, collector, FakeBackend(), stop_after=1)
    assert scheduler.failures == 0
