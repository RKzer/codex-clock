"""Upload client for the Codex Clock backend (stdlib only)."""

from __future__ import annotations

import json
import logging
import socket
import time
import urllib.error
import urllib.request
from typing import Any

from .errors import UploadError

logger = logging.getLogger("codex_clock.uploader")


class BackendClient:
    def __init__(
        self,
        base_url: str,
        upload_token: str,
        *,
        timeout: float = 15.0,
        retries: int = 3,
        backoff_seconds: tuple[float, ...] = (1.0, 2.0, 4.0),
    ):
        self.base_url = base_url.rstrip("/")
        self.upload_token = upload_token
        self.timeout = timeout
        self.retries = retries
        self.backoff_seconds = backoff_seconds

    def _request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        *,
        token: str | None = None,
        retry: bool = True,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        headers = {"Accept": "application/json"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if token:
            headers["Authorization"] = f"Bearer {token}"

        attempts = self.retries if retry else 1
        last_error: Exception | None = None
        for attempt in range(1, attempts + 1):
            request = urllib.request.Request(url, data=body, headers=headers, method=method)
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    raw = response.read().decode("utf-8", errors="replace")
                    return json.loads(raw) if raw else {}
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", errors="replace")[:500]
                last_error = UploadError(
                    f"{method} {path} returned HTTP {exc.code}",
                    detail=detail,
                )
                # Authentication and validation errors are not transient.
                if exc.code in (400, 401, 403, 404, 422):
                    raise last_error from exc
            except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as exc:
                last_error = UploadError(f"{method} {path} failed: {exc}")
            except json.JSONDecodeError as exc:
                last_error = UploadError(f"{method} {path} returned invalid JSON: {exc}")

            if attempt < attempts:
                delay = self.backoff_seconds[min(attempt - 1, len(self.backoff_seconds) - 1)]
                logger.warning(
                    "upload attempt %s/%s failed (%s); retrying in %.0fs",
                    attempt,
                    attempts,
                    last_error,
                    delay,
                )
                time.sleep(delay)

        assert last_error is not None
        raise last_error

    def post_status(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/api/v1/status", payload, token=self.upload_token)

    def read_refresh_state(self) -> dict[str, Any]:
        return self._request("GET", "/api/v1/refresh", token=self.upload_token, retry=False)

    def post_provider_status(self, provider_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/api/v1/providers/{provider_id}/status",
            payload,
            token=self.upload_token,
        )

    def read_provider_refreshes(self) -> dict[str, Any]:
        return self._request("GET", "/api/v1/providers/refresh", token=self.upload_token, retry=False)

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/api/v1/health", retry=False)
