"""Minimal stdio JSON-RPC client for `codex app-server`.

This is the phase-1 probe hardened for production use: bounded timeouts,
early-exit detection with the stderr tail, graceful shutdown, and answers to
server-initiated requests so the server never blocks on us.
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

from .errors import AppServerError, NotLoggedIn
from .winproc import popen_hidden

CLIENT_NAME = "codex-clock-collector"
CLIENT_VERSION = "0.3.0"


class AppServerClient:
    def __init__(
        self,
        command: list[str],
        *,
        request_timeout: float = 30.0,
        startup_timeout: float = 20.0,
        cwd: Path | None = None,
        env: dict[str, str] | None = None,
    ):
        self.command = command
        self.request_timeout = request_timeout
        self.startup_timeout = startup_timeout
        self.cwd = cwd
        self.env = env
        self.proc: subprocess.Popen[str] | None = None
        self._lines: queue.Queue[dict[str, Any]] = queue.Queue()
        self._stderr: deque[str] = deque(maxlen=80)
        self._seq = 0
        self._closed = False

    # -- lifecycle ---------------------------------------------------------
    def start(self) -> None:
        env = dict(os.environ if self.env is None else self.env)
        env.setdefault("RUST_BACKTRACE", "1")
        self.proc = popen_hidden(
            self.command,
            cwd=self.cwd,
            env=env,
        )
        threading.Thread(target=self._read_stdout, name="app-server-stdout", daemon=True).start()
        threading.Thread(target=self._read_stderr, name="app-server-stderr", daemon=True).start()

    def _read_stdout(self) -> None:
        assert self.proc and self.proc.stdout
        for line in self.proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                self._lines.put(json.loads(line))
            except json.JSONDecodeError:
                self._stderr.append(f"non-json stdout: {line[:200]}")

    def _read_stderr(self) -> None:
        assert self.proc and self.proc.stderr
        for line in self.proc.stderr:
            line = line.strip()
            if line:
                self._stderr.append(line)

    def _stderr_tail(self, limit: int = 800) -> str:
        text = " | ".join(self._stderr)
        return text[-limit:] if text else "<empty>"

    # -- JSON-RPC ----------------------------------------------------------
    def _send(self, payload: dict[str, Any]) -> None:
        if not self.proc or not self.proc.stdin:
            raise AppServerError("app-server stdin is not available")
        try:
            self.proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
            self.proc.stdin.flush()
        except (BrokenPipeError, OSError) as exc:
            raise AppServerError(
                f"failed to write to app-server: {exc}", detail=self._stderr_tail()
            ) from exc

    def request(
        self, method: str, params: dict[str, Any] | None = None, timeout: float | None = None
    ) -> dict[str, Any]:
        self._seq += 1
        request_id = self._seq
        message: dict[str, Any] = {"id": request_id, "method": method}
        if params is not None:
            message["params"] = params
        self._send(message)

        effective_timeout = self.request_timeout if timeout is None else timeout
        deadline = time.monotonic() + effective_timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise AppServerError(
                    f"{method}: no response within {effective_timeout}s",
                    detail=self._stderr_tail(),
                )
            try:
                incoming = self._lines.get(timeout=min(remaining, 0.5))
            except queue.Empty:
                if self.proc and self.proc.poll() is not None:
                    raise AppServerError(
                        f"app-server exited (code {self.proc.returncode}) before answering {method}",
                        detail=self._stderr_tail(),
                    )
                continue

            if incoming.get("id") == request_id and ("result" in incoming or "error" in incoming):
                if "error" in incoming:
                    error = incoming["error"]
                    raise AppServerError(
                        f"{method} failed: {json.dumps(error, ensure_ascii=False)}"
                    )
                result = incoming.get("result")
                return result if isinstance(result, dict) else {}

            if "id" in incoming and "method" in incoming:
                self._send(
                    {
                        "id": incoming["id"],
                        "error": {
                            "code": -32601,
                            "message": f"collector does not implement {incoming['method']}",
                        },
                    }
                )

    def notify(self, method: str) -> None:
        self._send({"method": method})

    def initialize(self) -> dict[str, Any]:
        result = self.request(
            "initialize",
            {
                "clientInfo": {
                    "name": CLIENT_NAME,
                    "title": "Codex Clock collector",
                    "version": CLIENT_VERSION,
                }
            },
            timeout=self.startup_timeout,
        )
        self.notify("initialized")
        return result

    def read_account(self) -> dict[str, Any]:
        result = self.request("account/read", {})
        account = result.get("account")
        if not account:
            raise NotLoggedIn(
                "Codex app-server is reachable but no account is logged in. Run `codex login`.",
                detail=f"requiresOpenaiAuth={result.get('requiresOpenaiAuth')}",
            )
        return result

    def read_rate_limits(self) -> dict[str, Any]:
        return self.request("account/rateLimits/read", {})

    # -- shutdown ----------------------------------------------------------
    def close(self, grace: float = 5.0) -> dict[str, Any]:
        info: dict[str, Any] = {"graceful": False, "forced": False, "exit_code": None}
        if self._closed or not self.proc:
            return info
        self._closed = True
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(timeout=grace)
            info["graceful"] = True
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            info["forced"] = True
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
        info["exit_code"] = self.proc.returncode
        return info

    def __enter__(self) -> "AppServerClient":
        self.start()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
