"""System tray facade.

pystray's Windows backend activates the default menu item on every left
``WM_LBUTTONUP``. Codex Clock deliberately wants single-click to do nothing and
double-click to restore the window, so ``_DoubleClickIcon`` intercepts that
message before delegating everything else (including the right-click menu) to
pystray.
"""

from __future__ import annotations

import ctypes
import time
from pathlib import Path
from typing import Callable

import pystray
from PIL import Image, ImageDraw
from pystray._win32 import win32

ROOT = Path(__file__).resolve().parents[1]
ICON_PATH = ROOT / "pwa" / "icons" / "icon-192.png"


def make_tray_image(ok: bool) -> Image.Image:
    image = Image.open(ICON_PATH).convert("RGBA").resize((64, 64), Image.LANCZOS)
    if not ok:
        draw = ImageDraw.Draw(image)
        draw.ellipse((43, 43, 61, 61), fill=(173, 62, 45, 255), outline=(255, 253, 248, 255), width=2)
    return image


class _DoubleClickIcon(pystray.Icon):
    def __init__(self, *args, on_double_click: Callable[[], None], **kwargs) -> None:
        self._on_double_click = on_double_click
        self._last_left_click = 0.0
        super().__init__(*args, **kwargs)

    def _on_notify(self, wparam, lparam):  # type: ignore[override]
        if lparam == win32.WM_LBUTTONUP:
            now = time.monotonic()
            threshold = ctypes.windll.user32.GetDoubleClickTime() / 1000.0
            if now - self._last_left_click <= threshold:
                self._last_left_click = 0.0
                self._on_double_click()
            else:
                # Single click: remember it, but do not open/toggle anything.
                self._last_left_click = now
            return

        # Right-click menu and every other notification stay pystray's job.
        return super()._on_notify(wparam, lparam)


class DesktopTray:
    def __init__(
        self,
        on_show: Callable[[], None],
        on_open_browser: Callable[[], None],
        on_quit: Callable[[], None],
        on_double_click: Callable[[], None] | None = None,
    ) -> None:
        self._on_show = on_show
        self._on_open_browser = on_open_browser
        self._on_quit = on_quit
        self._on_double_click = on_double_click or on_show
        self._status = "正在启动"
        self._healthy = True
        self._icon = _DoubleClickIcon(
            "CodexClock",
            make_tray_image(True),
            "Codex Clock",
            on_double_click=self._on_double_click,
            menu=pystray.Menu(
                pystray.MenuItem("显示/隐藏主窗口", self._show, default=True),
                pystray.MenuItem(lambda item: f"状态：{self._status}", self._noop, enabled=False),
                pystray.MenuItem("在浏览器中打开", self._open_browser),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("退出 Codex Clock", self._quit),
            ),
        )

    @staticmethod
    def _noop(icon=None, item=None) -> None:
        return None

    def _show(self, icon=None, item=None) -> None:
        self._on_show()

    def _open_browser(self, icon=None, item=None) -> None:
        self._on_open_browser()

    def _quit(self, icon=None, item=None) -> None:
        self._on_quit()

    def start(self) -> None:
        self._icon.run_detached()

    def set_status(self, text: str, healthy: bool) -> None:
        changed = text != self._status or healthy != self._healthy
        self._status = text
        self._healthy = healthy
        if not changed:
            return
        try:
            self._icon.title = f"Codex Clock — {text}"
            self._icon.icon = make_tray_image(healthy)
            self._icon.update_menu()
        except Exception:
            pass

    def stop(self) -> None:
        try:
            self._icon.stop()
        except Exception:
            pass
