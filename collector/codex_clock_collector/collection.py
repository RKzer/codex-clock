"""One collection cycle: discover -> app-server -> parse -> persist -> upload."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any, Callable

from .app_server import AppServerClient
from .config import CollectorConfig
from .discovery import CodexBinary, find_codex
from .errors import AppServerError, CollectorError, UploadError
from .ratelimits import ParsedQuota, normalize_rolling_full_resets, parse_rate_limits
from .state import StateStore
from .timeutil import now_iso, now_iso_ms
from .uploader import BackendClient

logger = logging.getLogger("codex_clock.collector")


@dataclass
class CollectionOutcome:
    payload: dict[str, Any]
    upload: dict[str, Any]
    binary: CodexBinary | None
    parsed: ParsedQuota


class Collector:
    def __init__(
        self,
        config: CollectorConfig,
        backend: BackendClient,
        state: StateStore,
        *,
        codex_finder: Callable[[Any], CodexBinary] = find_codex,
        command_override: list[str] | None = None,
    ):
        self.config = config
        self.backend = backend
        self.state = state
        self._find = codex_finder
        self._command_override = command_override

    def _read_quota(self) -> tuple[ParsedQuota, CodexBinary | None, str, str | None]:
        if self._command_override:
            command = list(self._command_override)
            binary = None
            source = "test_override"
            version = "test"
        else:
            binary = self._find(self.config.codex_path)
            command = binary.app_server_command
            source = binary.source
            version = binary.version
            logger.info("codex: %s | source=%s | version=%s", binary.path, source, version or "unknown")

        client = AppServerClient(
            command,
            request_timeout=self.config.app_server_timeout,
            startup_timeout=min(20.0, self.config.app_server_timeout),
        )
        client.start()
        try:
            client.initialize()
            client.read_account()
            logger.info("app-server handshake ok")
            raw = client.read_rate_limits()
        finally:
            info = client.close()
            logger.info(
                "app-server closed graceful=%s forced=%s exit=%s",
                info.get("graceful"),
                info.get("forced"),
                info.get("exit_code"),
            )

        parsed = normalize_rolling_full_resets(parse_rate_limits(raw), time.time())
        for anomaly in parsed.anomalies:
            logger.warning("rate-limit anomaly: %s", anomaly)
        logger.info(
            "parsed bucket=%s five_hour=%s weekly=%s",
            parsed.bucket_path,
            parsed.five_hour,
            parsed.weekly,
        )
        return parsed, binary, source, version

    def collect(
        self,
        refresh_handled_at: str | None = None,
        refresh_request_id: str | None = None,
        collector_started_at: str | None = None,
    ) -> CollectionOutcome:
        attempt_at = now_iso_ms()
        codex_started_at = now_iso_ms()
        codex_finished_at: str | None = None
        logger.info("collection started at %s", attempt_at)
        try:
            parsed, binary, source, version = self._read_quota()
            codex_finished_at = now_iso_ms()
            payload = {
                "updated_at": now_iso_ms(),
                "source": "codex_app_server",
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
                    "codex_started_at": codex_started_at,
                    "codex_finished_at": codex_finished_at,
                },
            }
            self.state.save_success(payload)
            logger.info("snapshot saved locally: updated_at=%s", payload["updated_at"])

            try:
                upload = self.backend.post_status(payload)
            except UploadError as exc:
                self.state.record_failure(attempt_at, f"upload: {exc.message}")
                logger.error("upload failed: %s", exc.message)
                raise

            logger.info("upload result: %s", upload)
            return CollectionOutcome(payload=payload, upload=upload, binary=binary, parsed=parsed)

        except CollectorError as exc:
            self._report_failure(
                attempt_at, exc, refresh_handled_at, refresh_request_id,
                collector_started_at, codex_started_at, codex_finished_at,
            )
            raise
        except Exception as exc:  # noqa: BLE001 - convert to a typed failure for the log
            wrapped = AppServerError(
                f"unexpected {type(exc).__name__}: {exc}",
                detail="see collector log for the traceback",
            )
            logger.exception("unexpected collection failure")
            self._report_failure(
                attempt_at, wrapped, refresh_handled_at, refresh_request_id,
                collector_started_at, codex_started_at, codex_finished_at,
            )
            raise wrapped from exc

    # -- failure reporting -------------------------------------------------
    def _failure_payload(
        self,
        attempt_at: str,
        error: CollectorError,
        refresh_handled_at: str | None,
        refresh_request_id: str | None = None,
        collector_started_at: str | None = None,
        codex_started_at: str | None = None,
        codex_finished_at: str | None = None,
    ) -> dict[str, Any]:
        previous = self.state.last_success_payload()
        status = "stale" if previous else "unavailable"
        windows = (
            previous.get("windows")
            if previous
            else {"five_hour": None, "weekly": None}
        )
        previous_meta = (previous or {}).get("meta") or {}
        return {
            "updated_at": (previous or {}).get("updated_at") or attempt_at,
            "source": "codex_app_server",
            "status": status,
            "windows": windows,
            "meta": {
                "last_attempt_at": attempt_at,
                "last_error": f"{error.kind}: {error.message}"[:500],
                "codex_cli_version": previous_meta.get("codex_cli_version"),
                "codex_source": previous_meta.get("codex_source"),
                "refresh_handled_at": refresh_handled_at,
                "refresh_request_id": refresh_request_id,
                "collector_started_at": collector_started_at,
                "codex_started_at": codex_started_at,
                "codex_finished_at": codex_finished_at,
            },
        }

    def _report_failure(
        self,
        attempt_at: str,
        error: CollectorError,
        refresh_handled_at: str | None,
        refresh_request_id: str | None = None,
        collector_started_at: str | None = None,
        codex_started_at: str | None = None,
        codex_finished_at: str | None = None,
    ) -> None:
        message = f"{error.kind}: {error.message}"
        self.state.record_failure(attempt_at, message[:500])
        logger.error("collection failed: %s", message)
        payload = self._failure_payload(
            attempt_at, error, refresh_handled_at, refresh_request_id,
            collector_started_at, codex_started_at, codex_finished_at,
        )
        try:
            result = self.backend.post_status(payload)
            logger.info("failure reported to backend: %s", result)
        except UploadError as exc:
            logger.warning("could not report failure to backend: %s", exc.message)


class NoopBackend(BackendClient):
    """Used by `status`/tests when the backend is intentionally absent."""

    def __init__(self) -> None:  # noqa: D401 - tiny stub
        pass

    def post_status(self, payload: dict[str, Any]) -> dict[str, Any]:
        return {"accepted": True, "reason": "noop"}

    def read_refresh_state(self) -> dict[str, Any]:
        return {"requested_at": None, "handled_at": None, "pending": False}

    def health(self) -> dict[str, Any]:
        return {"status": "ok"}
