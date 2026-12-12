"""Lifecycle for the desktop-managed FastAPI/Caddy/Collector stack.

Only PIDs recorded in the desktop-specific state file are ever stopped. Services
that were already running before the desktop process started are left alone.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BACKEND = "http://127.0.0.1:8787"
STATE_FILE = ROOT / ".runtime" / "desktop-stack.json"
START_SCRIPT = ROOT / "scripts" / "start_lan_stack.ps1"
STOP_SCRIPT = ROOT / "scripts" / "stop_lan_stack.ps1"
CREATE_NO_WINDOW = 0x08000000
_LOCAL_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def read_env(root: Path = ROOT) -> dict[str, str]:
    values: dict[str, str] = {}
    file = root / ".env"
    try:
        for line in file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip('"').strip("'")
    except OSError:
        pass
    return values


class ServiceManager:
    def __init__(
        self,
        root: Path = ROOT,
        state_file: Path = STATE_FILE,
        start_script: Path = START_SCRIPT,
        stop_script: Path = STOP_SCRIPT,
    ) -> None:
        self.root = root
        self.state_file = state_file
        self.start_script = start_script
        self.stop_script = stop_script
        self.state: dict[str, Any] = {}
        self.last_output = ""

    def _powershell(self) -> str:
        return shutil.which("powershell") or shutil.which("pwsh") or "powershell.exe"

    def _run(self, script: Path, arguments: list[str], timeout: float = 60) -> subprocess.CompletedProcess[str]:
        command = [
            self._powershell(),
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script),
            *arguments,
        ]
        # Do not use capture_output/PIPE here: the background services started by
        # start_lan_stack.ps1 inherit the pipe and keep it open, so communicate()
        # would wait forever for EOF. A file has no EOF dependency.
        log_path = self.root / ".runtime" / f"desktop-{script.stem}.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        startupinfo = None
        if os.name == "nt":
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startupinfo.wShowWindow = 0
        with log_path.open("w", encoding="utf-8", errors="replace") as log:
            result = subprocess.run(
                command,
                cwd=str(self.root),
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=timeout,
                startupinfo=startupinfo,
                creationflags=CREATE_NO_WINDOW,
            )
        try:
            self.last_output = log_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            self.last_output = ""
        return result

    def health(self) -> bool:
        try:
            with _LOCAL_OPENER.open(f"{BACKEND}/api/v1/health", timeout=2) as response:
                return response.status == 200
        except (urllib.error.URLError, TimeoutError, OSError):
            return False

    def status_payload(self) -> dict[str, Any] | None:
        token = read_env(self.root).get("VIEW_TOKEN")
        if not token:
            return None
        request = urllib.request.Request(
            f"{BACKEND}/api/v1/status",
            headers={"X-View-Token": token},
        )
        try:
            with _LOCAL_OPENER.open(request, timeout=3) as response:
                return json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            return None

    def _port_open(self, host: str, port: int, timeout: float = 0.25) -> bool:
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            return False

    def _try_reuse_healthy_stack(self) -> dict[str, Any] | None:
        if not self.state_file.is_file() or not self.health():
            return None
        try:
            state = json.loads(self.state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        lan_host = str(state.get("lan_host") or "")
        https_port = int(state.get("https_port") or 8443)
        if not lan_host or not self._port_open(lan_host, https_port):
            return None
        payload = self.status_payload()
        meta = (payload or {}).get("meta") or {}
        if meta.get("collector_online") is not True:
            return None
        self.state = state
        return state

    def ensure(self) -> dict[str, Any]:
        reused = self._try_reuse_healthy_stack()
        if reused is not None:
            return reused
        if not self.start_script.is_file():
            raise RuntimeError(f"start script not found: {self.start_script}")
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        result = self._run(
            self.start_script,
            ["-StateFile", str(self.state_file)],
            timeout=90,
        )
        if result.returncode != 0:
            tail = self.last_output.strip().splitlines()[-8:]
            raise RuntimeError("后台服务启动失败：\n" + "\n".join(tail))
        for _ in range(100):
            if self.health():
                break
            time.sleep(0.15)
        else:
            raise RuntimeError("FastAPI 未在预期时间内启动；请查看 .runtime/backend.err.log")
        try:
            self.state = json.loads(self.state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.state = {}
        return self.state

    def _stop_transport(self) -> Path:
        raw = read_env(self.root).get("CODEX_CLOCK_STATE_DIR", ".runtime/collector-state")
        path = Path(raw) if Path(raw).is_absolute() else self.root / raw
        return path

    def _request_collector_stop(self, timeout: float = 45.0) -> None:
        state_dir = self._stop_transport()
        request = state_dir / "stop.request"
        ack = state_dir / "stop.ack"
        try:
            state = json.loads(self.state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not state.get("collector_pid"):
            return
        state_dir.mkdir(parents=True, exist_ok=True)
        ack.unlink(missing_ok=True)
        request.write_text("stop\n", encoding="utf-8")
        started = time.monotonic()
        while time.monotonic() - started < timeout:
            if ack.exists():
                break
            proc = state.get("collector_pid")
            # The WindowsApps/venv launcher may have a child; the ack is the
            # authoritative completion signal.
            time.sleep(0.5)
        request.unlink(missing_ok=True)
        ack.unlink(missing_ok=True)

    def _wait_for_pending_refresh(self, timeout: float = 10.0) -> None:
        """Best-effort wait for a Collector task already in flight."""
        started = time.monotonic()
        while time.monotonic() - started < timeout:
            payload = self.status_payload()
            if not payload:
                return
            meta = payload.get("meta") or {}
            requested = meta.get("refresh_requested_at")
            handled = meta.get("refresh_handled_at")
            if not requested or handled:
                return
            if meta.get("collector_online") is False:
                return
            time.sleep(0.5)

    def shutdown(self) -> None:
        if not self.state_file.is_file():
            return
        self._wait_for_pending_refresh()
        self._request_collector_stop()
        try:
            result = self._run(self.stop_script, ["-StateFile", str(self.state_file)], timeout=30)
            if result.returncode != 0:
                self.last_output += "\nstop script returned " + str(result.returncode)
        except (OSError, subprocess.SubprocessError) as exc:
            self.last_output += "\nstop failed: " + str(exc)

    def describe_status(self) -> tuple[str, bool]:
        if not self.health():
            return "后台服务不可用", False
        payload = self.status_payload()
        if not payload:
            return "无法读取后台状态", False
        meta = payload.get("meta") or {}
        if meta.get("last_error"):
            return "采集异常", False
        if meta.get("collector_online") is False:
            return "采集器未运行", False
        return "后台服务正常", True
