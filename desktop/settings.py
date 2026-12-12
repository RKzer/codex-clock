"""Persistent desktop-only settings (Windows user profile, never SQLite)."""

from __future__ import annotations

import json
import os
from pathlib import Path

DEFAULT_CLOSE_BEHAVIOR = "tray"
VALID_CLOSE_BEHAVIORS = {"tray", "quit"}


def default_settings_path() -> Path:
    override = os.environ.get("CODEX_CLOCK_DESKTOP_SETTINGS")
    if override:
        return Path(override)
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "CodexClock" / "desktop-settings.json"
    return Path.home() / ".codex-clock" / "desktop-settings.json"


class DesktopSettings:
    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path else default_settings_path()

    def _read(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8-sig"))
            return data if isinstance(data, dict) else {}
        except (FileNotFoundError, OSError, ValueError, TypeError):
            return {}

    def load(self) -> dict:
        data = self._read()
        value = data.get("close_behavior")
        if value not in VALID_CLOSE_BEHAVIORS:
            value = DEFAULT_CLOSE_BEHAVIOR
        result = {"close_behavior": value}
        size = data.get("window_size")
        if isinstance(size, dict):
            width, height = size.get("width"), size.get("height")
            if isinstance(width, int) and isinstance(height, int) and width >= 900 and height >= 640:
                result["window_size"] = {"width": width, "height": height}
        return result

    def _write(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(self.path)

    def set_close_behavior(self, value: str) -> dict:
        if value not in VALID_CLOSE_BEHAVIORS:
            raise ValueError("close_behavior must be 'tray' or 'quit'")
        data = self._read()
        data["close_behavior"] = value
        self._write(data)
        return self.load()

    def set_window_size(self, width: int, height: int) -> dict:
        if not isinstance(width, int) or not isinstance(height, int):
            raise ValueError("window size must be integers")
        if width < 900 or height < 640:
            raise ValueError("window size is below the minimum")
        data = self._read()
        data["window_size"] = {"width": width, "height": height}
        self._write(data)
        return self.load()
