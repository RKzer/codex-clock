"""Collector configuration from environment variables and `.env`."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from .errors import ConfigError

REPO_ROOT = Path(__file__).resolve().parents[2]


def load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def default_state_dir() -> Path:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA")
        if base:
            return Path(base) / "CodexClock"
        return Path.home() / "AppData" / "Local" / "CodexClock"
    return Path.home() / ".local" / "state" / "codex-clock"


def _env_int(name: str, default: int, minimum: int = 1) -> int:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got {raw!r}") from exc
    if value < minimum:
        raise ConfigError(f"{name} must be >= {minimum}")
    return value


def _env_float(name: str, default: float, minimum: float = 1.0) -> float:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a number, got {raw!r}") from exc
    if value < minimum:
        raise ConfigError(f"{name} must be >= {minimum}")
    return value


@dataclass(frozen=True)
class CollectorConfig:
    server_url: str | None
    upload_token: str | None
    codex_path: Path | None
    state_dir: Path
    interval_seconds: int
    near_reset_seconds: int
    near_reset_interval_seconds: int
    refresh_poll_seconds: int
    app_server_timeout: float
    http_timeout: float
    log_level: str
    agy_path: Path | None = None

    @property
    def status_url(self) -> str:
        if not self.server_url:
            raise ConfigError("CODEX_CLOCK_SERVER is not configured")
        return self.server_url.rstrip("/") + "/api/v1/status"

    @property
    def refresh_url(self) -> str:
        if not self.server_url:
            raise ConfigError("CODEX_CLOCK_SERVER is not configured")
        return self.server_url.rstrip("/") + "/api/v1/refresh"

    @property
    def health_url(self) -> str:
        if not self.server_url:
            raise ConfigError("CODEX_CLOCK_SERVER is not configured")
        return self.server_url.rstrip("/") + "/api/v1/health"


def load_config(
    *,
    require_server: bool = True,
    require_token: bool = True,
    dotenv_path: Path | None = None,
) -> CollectorConfig:
    load_dotenv(dotenv_path or (REPO_ROOT / ".env"))

    server = os.environ.get("CODEX_CLOCK_SERVER", "").strip() or None
    token = os.environ.get("UPLOAD_TOKEN", "").strip() or None
    if require_server and not server:
        raise ConfigError("CODEX_CLOCK_SERVER is required (for example http://127.0.0.1:8787)")
    if require_server and server and not server.startswith(("http://", "https://")):
        raise ConfigError("CODEX_CLOCK_SERVER must start with http:// or https://")
    if require_token and not token:
        raise ConfigError("UPLOAD_TOKEN is required (see .env.example)")

    codex_path_raw = os.environ.get("CODEX_CLOCK_CODEX_PATH", "").strip()
    agy_path_raw = os.environ.get("CODEX_CLOCK_AGY_PATH", "").strip()
    state_raw = os.environ.get("CODEX_CLOCK_STATE_DIR", "").strip()

    return CollectorConfig(
        server_url=server,
        upload_token=token,
        codex_path=Path(codex_path_raw).expanduser() if codex_path_raw else None,
        agy_path=Path(agy_path_raw).expanduser() if agy_path_raw else None,
        state_dir=Path(state_raw).expanduser() if state_raw else default_state_dir(),
        interval_seconds=_env_int("CODEX_CLOCK_INTERVAL_SECONDS", 600, minimum=60),
        near_reset_seconds=_env_int("CODEX_CLOCK_NEAR_RESET_SECONDS", 300, minimum=60),
        near_reset_interval_seconds=_env_int("CODEX_CLOCK_NEAR_RESET_INTERVAL_SECONDS", 60, minimum=10),
        refresh_poll_seconds=_env_int("CODEX_CLOCK_REFRESH_POLL_SECONDS", 2, minimum=1),
        app_server_timeout=_env_float("CODEX_CLOCK_APP_SERVER_TIMEOUT", 30.0, minimum=5.0),
        http_timeout=_env_float("CODEX_CLOCK_HTTP_TIMEOUT", 15.0, minimum=3.0),
        log_level=os.environ.get("CODEX_CLOCK_LOG_LEVEL", "INFO").upper(),
    )


def platform_note() -> str:
    return f"{sys.platform} / Python {sys.version.split()[0]}"
