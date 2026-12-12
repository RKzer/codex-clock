"""Antigravity quota discovery, parsing, and collection via the official `agy` CLI."""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .config import CollectorConfig
from .errors import AgyNotFound, AppServerError, CollectorError, RateLimitParseError, UploadError
from .ratelimits import (
    FIVE_HOUR_MINUTES,
    MAX_UNIX_SECONDS,
    MIN_UNIX_SECONDS,
    WEEKLY_MINUTES,
    ParsedQuota,
    QuotaWindow,
    normalize_rolling_full_resets,
)
from .state import StateStore
from .timeutil import now_iso, now_iso_ms
from .uploader import BackendClient
from .winproc import run_hidden

_AGY_VERSION_CACHE: dict[tuple[str, int], str | None] = {}

logger = logging.getLogger("codex_clock.antigravity")

INSTALL_HINT = (
    "未检测到 Antigravity CLI (agy)。请安装官方 agy CLI 并登录后重试，"
    "或设置 CODEX_CLOCK_AGY_PATH 指向 agy 可执行文件。"
)


@dataclass(frozen=True)
class AgyBinary:
    path: Path
    source: str
    version: str | None

    @property
    def command(self) -> list[str]:
        if self.path.suffix.lower() in {".cmd", ".bat"}:
            return ["cmd.exe", "/d", "/c", str(self.path)]
        return [str(self.path)]

    @property
    def usage_command(self) -> list[str]:
        return self.command + ["usage", "--output-format", "json"]


def _read_agy_version(path: Path) -> str | None:
    cache_key: tuple[str, int] | None = None
    try:
        cache_key = (str(path.resolve()), path.stat().st_mtime_ns)
        if cache_key in _AGY_VERSION_CACHE:
            return _AGY_VERSION_CACHE[cache_key]
    except OSError:
        cache_key = None

    cmd = ["cmd.exe", "/d", "/c", str(path)] if path.suffix.lower() in {".cmd", ".bat"} else [str(path)]
    try:
        result = run_hidden(cmd + ["--version"], timeout=15)
    except (OSError, subprocess.SubprocessError):
        return None
    lines = [line.strip() for line in (result.stdout or "").splitlines() if line.strip()]
    version = lines[-1] if lines else None
    if cache_key is not None:
        _AGY_VERSION_CACHE[cache_key] = version
    return version


def find_agy(config_path: Path | None = None) -> AgyBinary:
    """Locate the official `agy` CLI without probing internal desktop processes."""
    if config_path is not None:
        path = config_path.expanduser()
        if not path.is_file():
            raise AgyNotFound(
                f"CODEX_CLOCK_AGY_PATH does not point to a file: {path}",
                detail=INSTALL_HINT,
            )
        return AgyBinary(path=path.resolve(), source="config", version=_read_agy_version(path))

    on_path = shutil.which("agy")
    if on_path:
        path = Path(on_path)
        return AgyBinary(path=path.resolve(), source="path", version=_read_agy_version(path))

    candidates = [
        Path.home() / ".local" / "bin" / "agy.exe",
        Path.home() / ".antigravity" / "bin" / "agy.exe",
    ]
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        candidates.append(Path(local_app) / "agy" / "bin" / "agy.exe")
        candidates.append(Path(local_app) / "Programs" / "Antigravity CLI" / "agy.exe")
    for candidate in candidates:
        if candidate.is_file():
            return AgyBinary(
                path=candidate.resolve(),
                source="standard_install",
                version=_read_agy_version(candidate),
            )

    raise AgyNotFound(
        "未检测到 agy CLI（仅检测了 CODEX_CLOCK_AGY_PATH、PATH 与标准 CLI 目录）。",
        detail=INSTALL_HINT,
    )


def _parse_reset_timestamp(value: Any, label: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(text)
        except ValueError as exc:
            raise RateLimitParseError(f"{label}.resets_at invalid timestamp: {value!r}") from exc
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp())
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RateLimitParseError(f"{label}.resets_at must be int, ISO string, or null", detail=repr(value))
    numeric = int(value)
    digits = len(str(abs(numeric)))
    if digits == 13:
        numeric = numeric // 1000
    if not MIN_UNIX_SECONDS <= numeric <= MAX_UNIX_SECONDS:
        raise RateLimitParseError(f"{label}.resets_at out of range: {value!r}")
    return numeric


def _parse_used_percent(raw: dict[str, Any], label: str) -> int:
    used = raw.get("used_percent")
    if used is None:
        used = raw.get("usedPercent")
    if used is None:
        remaining = raw.get("remaining_percent")
        if remaining is None:
            remaining = raw.get("remainingPercent")
        if remaining is None:
            fraction = raw.get("remaining_fraction")
            if fraction is None:
                fraction = raw.get("remainingFraction")
            if isinstance(fraction, (int, float)) and not isinstance(fraction, bool):
                remaining = round(float(fraction) * 100)
        if isinstance(remaining, (int, float)) and not isinstance(remaining, bool):
            used = 100 - round(float(remaining))
    if isinstance(used, bool) or not isinstance(used, (int, float)):
        raise RateLimitParseError(f"{label}: missing used_percent/remaining_percent")
    clamped = max(0, min(100, round(float(used))))
    return clamped


def _window_from_dict(raw: dict[str, Any], default_minutes: int, label: str) -> QuotaWindow:
    duration = raw.get("window_minutes") or raw.get("windowDurationMins") or default_minutes
    if isinstance(duration, bool) or not isinstance(duration, int) or duration <= 0:
        raise RateLimitParseError(f"{label}: invalid window_minutes={duration!r}")
    used = _parse_used_percent(raw, label)
    resets = _parse_reset_timestamp(
        raw.get("resets_at")
        if "resets_at" in raw
        else raw.get("resetsAt", raw.get("reset_time", raw.get("resetTime"))),
        label,
    )
    return QuotaWindow(used_percent=used, resets_at=resets, window_minutes=duration)


def _parse_agy_groups(groups: list[Any]) -> tuple[QuotaWindow | None, QuotaWindow | None]:
    # Prefer the Gemini group if present, otherwise use the first group containing 5h/weekly buckets.
    ordered = sorted(
        (g for g in groups if isinstance(g, dict)),
        key=lambda g: (0 if "gemini" in str(g.get("name") or "").lower() else 1),
    )
    for group in ordered:
        buckets = group.get("buckets")
        if not isinstance(buckets, list):
            continue
        five_hour: QuotaWindow | None = None
        weekly: QuotaWindow | None = None
        for idx, bucket in enumerate(buckets):
            if not isinstance(bucket, dict):
                continue
            window_kind = str(bucket.get("window") or "").lower()
            bucket_id = str(bucket.get("id") or "").lower()
            if window_kind in ("5h", "five_hour", "5_hour") or "5h" in bucket_id:
                if five_hour is None:
                    five_hour = _window_from_dict(bucket, FIVE_HOUR_MINUTES, f"buckets[{idx}]")
            elif window_kind in ("weekly", "week", "7d") or "weekly" in bucket_id:
                if weekly is None:
                    weekly = _window_from_dict(bucket, WEEKLY_MINUTES, f"buckets[{idx}]")
        if five_hour is not None or weekly is not None:
            return five_hour, weekly
    return None, None


def parse_agy_usage(raw_output: str) -> ParsedQuota:
    """Parse JSON output from `agy usage --output-format json`."""
    try:
        data = json.loads(raw_output)
    except json.JSONDecodeError as exc:
        raise RateLimitParseError(f"agy usage returned non-JSON output: {exc}") from exc
    if not isinstance(data, dict):
        raise RateLimitParseError("agy usage JSON root must be an object")

    five_hour: QuotaWindow | None = None
    weekly: QuotaWindow | None = None

    command_data = ((data.get("command") or {}).get("data") if isinstance(data.get("command"), dict) else None)
    groups = (command_data or {}).get("groups") if isinstance(command_data, dict) else data.get("groups")
    if isinstance(groups, list):
        five_hour, weekly = _parse_agy_groups(groups)

    container = data.get("windows") if isinstance(data.get("windows"), dict) else data
    if five_hour is None:
        raw_five = container.get("five_hour") or container.get("fiveHour")
        if isinstance(raw_five, dict):
            five_hour = _window_from_dict(raw_five, FIVE_HOUR_MINUTES, "five_hour")

    if weekly is None:
        raw_week = container.get("weekly")
        if isinstance(raw_week, dict):
            weekly = _window_from_dict(raw_week, WEEKLY_MINUTES, "weekly")

    items = data.get("quotas") or data.get("limits") or data.get("buckets")
    if (five_hour is None and weekly is None) and isinstance(items, list):
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            mins = item.get("window_minutes") or item.get("windowDurationMins")
            name = str(item.get("name") or item.get("period") or item.get("window") or "").lower()
            if mins == FIVE_HOUR_MINUTES or ("5" in name and "hour" in name) or "5h" in name:
                if five_hour is None:
                    five_hour = _window_from_dict(item, FIVE_HOUR_MINUTES, f"quotas[{index}]")
            elif mins == WEEKLY_MINUTES or "week" in name:
                if weekly is None:
                    weekly = _window_from_dict(item, WEEKLY_MINUTES, f"quotas[{index}]")

    if five_hour is None and weekly is None:
        raise RateLimitParseError("agy usage JSON did not contain five_hour or weekly quota windows")

    return ParsedQuota(
        five_hour=five_hour,
        weekly=weekly,
        limit_id="antigravity",
        bucket_path="agy_usage",
    )


class AntigravityCollector:
    """Collect Antigravity quota via `agy` CLI and upload to `/api/v1/providers/antigravity/status`."""

    provider_id = "antigravity"

    def __init__(
        self,
        config: CollectorConfig,
        backend: BackendClient,
        state: StateStore,
        *,
        agy_finder: Callable[[Path | None], AgyBinary] = find_agy,
        command_override: list[str] | None = None,
    ):
        self.config = config
        self.backend = backend
        self.state = state
        self._find = agy_finder
        self._command_override = command_override

    def _read_quota(self) -> tuple[ParsedQuota, str, str | None]:
        if self._command_override:
            command = list(self._command_override)
            source = "test_override"
            version = "test"
        else:
            binary = self._find(self.config.agy_path)
            command = binary.usage_command
            source = binary.source
            version = binary.version

        try:
            result = run_hidden(command, timeout=self.config.app_server_timeout)
        except (OSError, subprocess.SubprocessError) as exc:
            raise AppServerError(f"failed to run agy usage: {exc}") from exc

        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "").strip()[:400]
            raise AppServerError(
                f"agy usage exited with code {result.returncode}",
                detail=detail or None,
            )

        parsed = normalize_rolling_full_resets(parse_agy_usage(result.stdout), time.time())
        return parsed, source, version

    def collect(
        self,
        refresh_handled_at: str | None = None,
        refresh_request_id: str | None = None,
        collector_started_at: str | None = None,
    ) -> dict[str, Any]:
        attempt_at = now_iso_ms()
        started_at = now_iso_ms()
        finished_at: str | None = None
        try:
            parsed, source, version = self._read_quota()
            finished_at = now_iso_ms()
            payload = {
                "updated_at": now_iso_ms(),
                "source": "antigravity_cli",
                "status": "valid",
                "windows": parsed.as_windows(),
                "meta": {
                    "last_attempt_at": attempt_at,
                    "last_error": None,
                    "codex_cli_version": version,
                    "codex_source": source,
                    "refresh_handled_at": refresh_handled_at,
                    "refresh_request_id": refresh_request_id,
                    "collector_started_at": collector_started_at,
                    "codex_started_at": started_at,
                    "codex_finished_at": finished_at,
                },
            }
            self.state.save_success(payload)
            try:
                upload = self.backend.post_provider_status(self.provider_id, payload)
            except UploadError as exc:
                self.state.record_failure(attempt_at, f"upload: {exc.message}")
                raise
            return {"payload": payload, "upload": upload}
        except CollectorError as exc:
            self._report_failure(
                attempt_at,
                exc,
                refresh_handled_at,
                refresh_request_id,
                collector_started_at,
                started_at,
                finished_at,
            )
            raise
        except Exception as exc:  # noqa: BLE001
            wrapped = AppServerError(f"unexpected {type(exc).__name__}: {exc}")
            self._report_failure(
                attempt_at,
                wrapped,
                refresh_handled_at,
                refresh_request_id,
                collector_started_at,
                started_at,
                finished_at,
            )
            raise wrapped from exc

    def _report_failure(
        self,
        attempt_at: str,
        error: CollectorError,
        refresh_handled_at: str | None,
        refresh_request_id: str | None,
        collector_started_at: str | None,
        started_at: str | None,
        finished_at: str | None,
    ) -> None:
        message = f"{error.kind}: {error.message}"
        self.state.record_failure(attempt_at, message[:500])
        previous = self.state.last_success_payload()
        previous_meta = (previous or {}).get("meta") or {}
        payload = {
            "updated_at": (previous or {}).get("updated_at") or attempt_at,
            "source": "antigravity_cli",
            "status": "stale" if previous else "unavailable",
            "windows": previous.get("windows") if previous else {"five_hour": None, "weekly": None},
            "meta": {
                "last_attempt_at": attempt_at,
                "last_error": message[:500],
                "codex_cli_version": previous_meta.get("codex_cli_version"),
                "codex_source": previous_meta.get("codex_source"),
                "refresh_handled_at": refresh_handled_at,
                "refresh_request_id": refresh_request_id,
                "collector_started_at": collector_started_at,
                "codex_started_at": started_at,
                "codex_finished_at": finished_at,
            },
        }
        try:
            self.backend.post_provider_status(self.provider_id, payload)
        except UploadError as exc:
            logger.warning("could not report antigravity failure to backend: %s", exc.message)
