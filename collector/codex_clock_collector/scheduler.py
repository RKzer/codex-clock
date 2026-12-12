"""Collection scheduling and remote-refresh polling.

Rules (V0.2 supplement):
* collect immediately on start;
* normally every 10 minutes;
* every minute when a reset is within 5 minutes, or a window's ``resets_at``
  has passed without fresh data (awaiting confirmation);
* wake exactly at a known reset boundary;
* on failure retry with exponential backoff, then settle to the normal cadence;
* never run two collections concurrently (single loop + process lock).
"""

from __future__ import annotations

import logging
import time
from typing import Any, Callable

from .collection import CollectionOutcome, Collector
from .config import CollectorConfig
from .errors import CollectorError, UploadError
from .state import StateStore
from .timeutil import now_iso_ms
from .uploader import BackendClient

logger = logging.getLogger("codex_clock.scheduler")

MAX_FAST_RETRIES = 5


def compute_delay(
    payload: dict[str, Any] | None,
    now_epoch: float,
    failures: int,
    config: CollectorConfig,
) -> float:
    if failures > 0:
        if failures <= MAX_FAST_RETRIES:
            return float(min(30 * (2 ** (failures - 1)), 480))
        return float(config.interval_seconds)

    delay = float(config.interval_seconds)
    if not payload:
        return delay
    windows = payload.get("windows") or {}
    for key in ("five_hour", "weekly"):
        window = windows.get(key)
        if not isinstance(window, dict):
            continue
        resets_at = window.get("resets_at")
        if resets_at is None:
            continue
        try:
            delta = float(resets_at) - now_epoch
        except (TypeError, ValueError):
            continue
        if delta <= config.near_reset_seconds:
            # Covers "within 5 minutes" and "reset time passed, no new state".
            delay = min(delay, float(config.near_reset_interval_seconds))
        else:
            # Wake exactly at the reset boundary instead of waiting for the
            # next 10-minute tick.
            delay = min(delay, delta)
    return max(1.0, delay)


class _ExtraProviderRunner:
    def __init__(self, provider_id: str, collector: Any, initial_due: float) -> None:
        self.provider_id = provider_id
        self.collector = collector
        self.next_due = initial_due
        self.failures = 0
        self.pending_refresh_at: str | None = None
        self.pending_request_id: str | None = None
        self.pending_collector_started_at: str | None = None


class Scheduler:
    def __init__(
        self,
        config: CollectorConfig,
        collector: Collector,
        backend: BackendClient,
        state: StateStore,
        *,
        extra_providers: list[tuple[str, Any]] | None = None,
        clock: Callable[[], float] = time.time,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        tick_seconds: float = 1.0,
    ):
        self.config = config
        self.collector = collector
        self.backend = backend
        self.state = state
        self.clock = clock
        self.monotonic = monotonic
        self.sleep = sleep
        self.tick_seconds = tick_seconds
        self.failures = 0
        self.pending_refresh_at: str | None = None
        self.pending_request_id: str | None = None
        self.pending_collector_started_at: str | None = None
        self._last_refresh_poll = float("-inf")
        now = self.monotonic()
        self._extra = [
            _ExtraProviderRunner(pid, provider_collector, now)
            for pid, provider_collector in (extra_providers or [])
        ]

    def run_once(self, refresh_handled_at: str | None = None) -> CollectionOutcome:
        return self.collector.collect(refresh_handled_at=refresh_handled_at)

    def _poll_refresh(self) -> bool:
        """Return True only when a *new* remote refresh request was observed."""
        now = self.monotonic()
        if now - self._last_refresh_poll < self.config.refresh_poll_seconds:
            return False
        self._last_refresh_poll = now
        codex_triggered = False
        try:
            state = self.backend.read_refresh_state()
            if state.get("pending") and state.get("requested_at"):
                requested_at = state["requested_at"]
                if requested_at != self.pending_refresh_at:
                    logger.info("remote refresh requested at %s", requested_at)
                    self.pending_refresh_at = requested_at
                    self.pending_request_id = state.get("request_id")
                    self.pending_collector_started_at = now_iso_ms()
                    codex_triggered = True
        except UploadError as exc:
            logger.debug("refresh poll failed: %s", exc.message)

        if self._extra and hasattr(self.backend, "read_provider_refreshes"):
            try:
                provider_states = (self.backend.read_provider_refreshes() or {}).get("providers") or {}
                for runner in self._extra:
                    pstate = provider_states.get(runner.provider_id) or {}
                    if pstate.get("pending") and pstate.get("requested_at"):
                        requested_at = pstate["requested_at"]
                        if requested_at != runner.pending_refresh_at:
                            logger.info(
                                "remote refresh requested provider=%s at %s",
                                runner.provider_id,
                                requested_at,
                            )
                            runner.pending_refresh_at = requested_at
                            runner.pending_request_id = pstate.get("request_id")
                            runner.pending_collector_started_at = now_iso_ms()
                            runner.next_due = min(runner.next_due, now)
            except UploadError as exc:
                logger.debug("provider refresh poll failed: %s", exc.message)

        return codex_triggered

    def _run_extra_due(self, now: float) -> float | None:
        earliest: float | None = None
        for runner in self._extra:
            if now >= runner.next_due:
                try:
                    runner.collector.collect(
                        refresh_handled_at=runner.pending_refresh_at,
                        refresh_request_id=runner.pending_request_id,
                        collector_started_at=runner.pending_collector_started_at,
                    )
                    runner.failures = 0
                    runner.pending_refresh_at = None
                    runner.pending_request_id = None
                    runner.pending_collector_started_at = None
                except CollectorError as exc:
                    runner.failures += 1
                    runner.pending_refresh_at = None
                    runner.pending_request_id = None
                    runner.pending_collector_started_at = None
                    logger.info(
                        "provider=%s collection skipped/failed kind=%s failures=%s: %s",
                        runner.provider_id,
                        exc.kind,
                        runner.failures,
                        exc.message,
                    )
                payload = runner.collector.state.last_success_payload()
                delay = compute_delay(payload, self.clock(), runner.failures, self.config)
                runner.next_due = self.monotonic() + delay
            earliest = runner.next_due if earliest is None else min(earliest, runner.next_due)
        return earliest

    def run(self, stop: Callable[[], bool] = lambda: False) -> None:
        next_due = self.monotonic()
        logger.info(
            "scheduler started interval=%ss near=%ss near_interval=%ss tick=%ss",
            self.config.interval_seconds,
            self.config.near_reset_seconds,
            self.config.near_reset_interval_seconds,
            self.tick_seconds,
        )
        while not stop():
            now = self.monotonic()
            if self._poll_refresh():
                # One immediate attempt per request; failures keep normal backoff.
                next_due = min(next_due, now)

            if now >= next_due:
                try:
                    outcome = self.collector.collect(
                        refresh_handled_at=self.pending_refresh_at,
                        refresh_request_id=self.pending_request_id,
                        collector_started_at=self.pending_collector_started_at,
                    )
                    accepted = outcome.upload.get("accepted")
                    logger.info("collection succeeded (upload accepted=%s)", accepted)
                    self.failures = 0
                    self.pending_refresh_at = None
                    self.pending_request_id = None
                    self.pending_collector_started_at = None
                except CollectorError as exc:
                    self.failures += 1
                    logger.warning(
                        "collection failed kind=%s failures=%s: %s",
                        exc.kind,
                        self.failures,
                        exc.message,
                    )
                payload = self.state.last_success_payload()
                delay = compute_delay(payload, self.clock(), self.failures, self.config)
                next_due = self.monotonic() + delay
                logger.info("next collection in %.0fs", delay)

            extra_due = self._run_extra_due(self.monotonic())
            nearest_due = next_due if extra_due is None else min(next_due, extra_due)
            wait = max(0.5, min(self.tick_seconds, nearest_due - self.monotonic()))
            self.sleep(wait)
