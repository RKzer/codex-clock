"""Configuration for the Codex Clock backend.

All configuration comes from environment variables (optionally seeded from a
`.env` file at the repository root). Tokens have no insecure defaults: the
process refuses to start without them.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
VERSION = "1.0.0"


class ConfigError(RuntimeError):
    """Raised when required configuration is missing or invalid."""


def load_dotenv(path: Path) -> None:
    """Load KEY=VALUE pairs without overriding variables already in the environment."""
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


def _env_int(name: str, default: int, minimum: int = 0) -> int:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got {raw!r}") from exc
    if value < minimum:
        raise ConfigError(f"{name} must be >= {minimum}, got {value}")
    return value


def _env_float(name: str, default: float, minimum: float = 0.0) -> float:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a number, got {raw!r}") from exc
    if value < minimum:
        raise ConfigError(f"{name} must be >= {minimum}, got {value}")
    return value


def _resolve(path_value: str | None, default: Path) -> Path:
    path = Path(path_value).expanduser() if path_value else default
    if not path.is_absolute():
        path = (REPO_ROOT / path).resolve()
    return path


@dataclass(frozen=True)
class Settings:
    db_path: Path
    pwa_dir: Path
    upload_token: str
    view_token: str
    stale_after_seconds: int
    deepseek_balance_api_key: str = ""
    deepseek_balance_url: str = "https://api.deepseek.com/user/balance"
    deepseek_refresh_seconds: int = 300
    deepseek_timeout_seconds: float = 10.0


def load_settings(require_tokens: bool = True) -> Settings:
    load_dotenv(REPO_ROOT / ".env")

    upload_token = os.environ.get("UPLOAD_TOKEN", "")
    view_token = os.environ.get("VIEW_TOKEN", "")
    if require_tokens:
        if not upload_token:
            raise ConfigError("UPLOAD_TOKEN is required (see .env.example)")
        if not view_token:
            raise ConfigError("VIEW_TOKEN is required (see .env.example)")
        if len(upload_token) < 16:
            raise ConfigError("UPLOAD_TOKEN must be at least 16 characters")
        if len(view_token) < 16:
            raise ConfigError("VIEW_TOKEN must be at least 16 characters")
        if upload_token == view_token:
            raise ConfigError("UPLOAD_TOKEN and VIEW_TOKEN must differ")

    db_default = REPO_ROOT / "data" / "codex_clock.sqlite3"
    pwa_default = REPO_ROOT / "pwa"

    return Settings(
        db_path=_resolve(os.environ.get("CODEX_CLOCK_DB"), db_default),
        pwa_dir=_resolve(os.environ.get("CODEX_CLOCK_PWA_DIR"), pwa_default),
        upload_token=upload_token,
        view_token=view_token,
        stale_after_seconds=_env_int("STALE_AFTER_SECONDS", 900, minimum=60),
        deepseek_balance_api_key=os.environ.get("DEEPSEEK_BALANCE_API_KEY", "").strip(),
        deepseek_balance_url=os.environ.get(
            "DEEPSEEK_BALANCE_URL", "https://api.deepseek.com/user/balance"
        ).strip(),
        deepseek_refresh_seconds=_env_int("DEEPSEEK_REFRESH_SECONDS", 300, minimum=60),
        deepseek_timeout_seconds=_env_float("DEEPSEEK_TIMEOUT_SECONDS", 10.0, minimum=1.0),
    )
