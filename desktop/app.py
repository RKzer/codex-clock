"""Codex Clock Windows desktop entry point.

The desktop shell is only a pywebview window over the existing FastAPI/PWA
origin. It never collects quota itself and never uses a second database.
"""

from __future__ import annotations

import argparse
import ctypes
import faulthandler
import json
import logging
import logging.handlers
import os
import sys
import threading
import time
import webbrowser
from ctypes import wintypes
from pathlib import Path
from typing import Any

# Python.NET 3.2 on Windows defaults to .NET Framework, which cannot resolve
# Python.Runtime.Loader.Initialize for the netstandard assembly. Use the
# installed WindowsDesktop runtime explicitly before importing pywebview.
ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("PYTHONNET_RUNTIME", "coreclr")
os.environ.setdefault(
    "PYTHONNET_CORECLR_RUNTIME_CONFIG",
    str(ROOT / "desktop" / "runtimeconfig.json"),
)

import clr  # noqa: E402

try:
    clr.AddReference("Microsoft.Win32.SystemEvents")
except Exception:
    pass

import webview  # noqa: E402
from .pywebview_compat import patch_winforms  # noqa: E402

from .integrity import LOW_INTEGRITY, integrity_rid  # noqa: E402
from .lifecycle import ROOT, ServiceManager, read_env  # noqa: E402
from .settings import DesktopSettings, default_settings_path  # noqa: E402
from .single_instance import SingleInstance  # noqa: E402
from .taskbar import apply_window_icon, set_app_user_model_id  # noqa: E402
from .native_tray import find_main_window  # noqa: E402
from .tray import DesktopTray  # noqa: E402

BASE_URL = "http://127.0.0.1:8787/?desktop=1&v=18"
PID_FILE = ROOT / ".runtime" / "desktop-app.pid"
QUIT_FLAG = ROOT / ".runtime" / "desktop.quit"
SHOW_FLAG = ROOT / ".runtime" / "desktop.show"
ICON = ROOT / "pwa" / "icons" / "codex-clock.ico"

logger = logging.getLogger("codex_clock.desktop")
_user32 = ctypes.windll.user32
_user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
_user32.PostMessageW.restype = wintypes.BOOL
_TRACE_FILE = ROOT / ".runtime" / "desktop-trace.txt"


def _trace(message: str) -> None:
    try:
        _TRACE_FILE.parent.mkdir(parents=True, exist_ok=True)
        with _TRACE_FILE.open("a", encoding="utf-8") as handle:
            handle.write(f"{os.getpid()} {time.strftime('%H:%M:%S')} {message}\n")
    except OSError:
        pass


def _message(title: str, text: str) -> None:
    try:
        ctypes.windll.user32.MessageBoxW(0, text, title, 0x10)
    except Exception:
        print(f"{title}: {text}", file=sys.stderr)


def _setup_logging(debug: bool) -> None:
    log_dir = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "CodexClock"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "desktop.log"
    try:
        handler = logging.handlers.RotatingFileHandler(
            log_path, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
        )
    except PermissionError:
        # Development/sandbox fallback; a normal Windows user profile is writable.
        log_path = ROOT / ".runtime" / "desktop.log"
        handler = logging.handlers.RotatingFileHandler(
            log_path, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
        )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if debug else logging.INFO)
    root.addHandler(handler)
    if debug:
        root.addHandler(logging.StreamHandler(sys.stderr))


class DesktopApi:
    """Small JS bridge; only desktop-local settings and window actions."""

    def __init__(self, app: "DesktopApp") -> None:
        self._app = app

    def get_desktop_settings(self) -> dict[str, Any]:
        return {**self._app.settings.load(), "desktop": True}

    def set_close_behavior(self, value: str) -> dict[str, Any]:
        return self._app.settings.set_close_behavior(value)

    def get_window_options(self) -> dict[str, Any]:
        return self._app.get_window_options()

    def set_window_size(self, width: int, height: int) -> dict[str, Any]:
        return self._app.set_window_size(int(width), int(height))

    def show_window(self) -> None:
        self._app.show_window()

    def open_in_browser(self) -> None:
        self._app.open_in_browser()

    def quit_app(self) -> None:
        self._app.request_quit()


DEFAULT_WINDOW_SIZE = (1280, 960)
COMMON_WINDOW_SIZES = (
    (1024, 768, "4:3"),
    (1152, 864, "4:3"),
    (1280, 720, "16:9"),
    (1280, 960, "4:3"),
    (1366, 768, "16:9"),
    (1440, 1080, "4:3"),
    (1600, 900, "16:9"),
    (1600, 1200, "4:3"),
    (1920, 1080, "16:9"),
    (2048, 1536, "4:3"),
    (2560, 1440, "16:9"),
    (3840, 2160, "16:9"),
)


def screen_size() -> tuple[int, int]:
    user32 = ctypes.windll.user32
    return int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1))


class DesktopApp:
    def __init__(self, debug: bool = False, tab: str = "") -> None:
        self.debug = debug
        self.tab = tab if tab in {"local", "more", "settings"} else ""
        self.settings = DesktopSettings()
        self.manager = ServiceManager()
        self.window: webview.Window | None = None
        self.api = DesktopApi(self)
        self.tray: DesktopTray | None = None
        self._exit_requested = False
        self._quit_worker_started = False
        self._cleanup_lock = threading.Lock()
        self._cleaned_up = False
        self._monitor_stop = threading.Event()
        self._monitor_thread: threading.Thread | None = None

    # ------------------------------------------------------------- lifecycle
    def run(self) -> int:
        _trace("run:start")
        _setup_logging(self.debug)
        _trace("run:logging")
        level = integrity_rid()
        _trace(f"run:integrity={level}")
        if level == LOW_INTEGRITY:
            _message("Codex Clock", "当前进程处于 Windows 低完整性/受限会话。\n\n请关闭此启动窗口，从文件资源管理器双击桌面 Codex Clock 图标（或项目里的 Start Codex Clock.cmd）启动。\n\n低完整性会话无法创建托盘图标，也无法让 Codex app-server 写入 %USERPROFILE%\\.codex。")
            return 1
        set_app_user_model_id()
        single = SingleInstance()
        if single.already_running:
            SHOW_FLAG.parent.mkdir(parents=True, exist_ok=True)
            SHOW_FLAG.write_text("show\n", encoding="utf-8")
            single.close()
            return 0
        try:
            self._write_pid()
            QUIT_FLAG.unlink(missing_ok=True)
            SHOW_FLAG.unlink(missing_ok=True)
            _trace("run:before-ensure")
            try:
                self.manager.ensure()
                _trace("run:after-ensure")
            except Exception as exc:
                logger.exception("service startup failed")
                _message("Codex Clock", str(exc))
                return 1

            _trace("run:before-window")
            saved = self.settings.load().get("window_size") or {}
            width = int(saved.get("width", DEFAULT_WINDOW_SIZE[0]))
            height = int(saved.get("height", DEFAULT_WINDOW_SIZE[1]))
            self.window = webview.create_window(
                "Codex Clock",
                BASE_URL + (f"&tab={self.tab}" if self.tab else ""),
                js_api=self.api,
                width=width,
                height=height,
                min_size=(900, 640),
                resizable=True,
                background_color="#f2ece2",
                text_select=True,
            )
            _trace("run:after-window")
            self.window.events.closing += self._on_closing
            self.window.events.loaded += self._on_loaded
            _trace("run:before-patch")
            patch_winforms()
            _trace("run:after-patch")
            self.tray = DesktopTray(
                on_show=self.toggle_window,
                on_open_browser=self.open_in_browser,
                on_quit=self.request_quit,
                on_double_click=self.show_window,
            )
            try:
                self.tray.start()
            except Exception:
                logger.exception("tray unavailable; continuing with window only")
                self.tray = None
            self._start_monitor()
            _trace("run:before-webview")
            storage = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "CodexClock" / "webview-v10"
            try:
                storage.mkdir(parents=True, exist_ok=True)
            except PermissionError:
                storage = ROOT / ".runtime" / "webview-v10"
                storage.mkdir(parents=True, exist_ok=True)
            _trace("run:start-webview")
            webview.start(
                gui="edgechromium",
                debug=self.debug,
                private_mode=False,
                storage_path=str(storage),
                icon=str(ICON) if ICON.is_file() else None,
            )
            return 0
        except Exception as exc:
            logger.exception("desktop failed")
            _message("Codex Clock", f"桌面程序启动失败：\n{exc}")
            return 1
        finally:
            self._cleanup()
            single.close()

    def _on_loaded(self) -> None:
        if not self.window:
            return
        if not getattr(self, "_token_injected", False):
            token = read_env().get("VIEW_TOKEN")
            if token:
                self._token_injected = True
                try:
                    self.window.evaluate_js(
                        "localStorage.setItem('codex-clock.token.v3', " + json.dumps(token) + "); location.reload();"
                    )
                    return
                except Exception:
                    logger.debug("token injection failed", exc_info=True)
        try:
            self.window.restore()
            self.window.show()
            apply_window_icon()
        except Exception:
            logger.debug("restore/show/icon after load failed", exc_info=True)

    def _write_pid(self) -> None:
        PID_FILE.parent.mkdir(parents=True, exist_ok=True)
        PID_FILE.write_text(
            json.dumps({"pid": os.getpid(), "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}),
            encoding="utf-8",
        )

    def _cleanup(self) -> None:
        with self._cleanup_lock:
            if self._cleaned_up:
                return
            self._cleaned_up = True
        self._monitor_stop.set()
        if self._monitor_thread and self._monitor_thread.is_alive():
            self._monitor_thread.join(timeout=3)
        if self.tray:
            self.tray.stop()
        try:
            self.manager.shutdown()
        except Exception:
            logger.exception("service shutdown failed")
        PID_FILE.unlink(missing_ok=True)
        QUIT_FLAG.unlink(missing_ok=True)
        SHOW_FLAG.unlink(missing_ok=True)
        logger.info("desktop exited")

    # -------------------------------------------------------------- commands
    def _start_monitor(self) -> None:
        self._monitor_thread = threading.Thread(target=self._monitor_loop, daemon=True, name="codex-clock-monitor")
        self._monitor_thread.start()

    def _monitor_loop(self) -> None:
        while not self._monitor_stop.wait(1):
            if SHOW_FLAG.exists():
                SHOW_FLAG.unlink(missing_ok=True)
                self.show_window()
                continue
            if QUIT_FLAG.exists():
                logger.info("quit flag observed")
                self.request_quit()
                return
            try:
                text, healthy = self.manager.describe_status()
                if self.tray:
                    self.tray.set_status(text, healthy)
            except Exception:
                logger.exception("tray status poll failed")

    def show_window(self) -> None:
        if not self.window:
            return
        hwnd = find_main_window()
        if hwnd:
            user32 = ctypes.windll.user32
            user32.ShowWindow(hwnd, 9)   # SW_RESTORE
            user32.ShowWindow(hwnd, 5)   # SW_SHOW
            user32.SetForegroundWindow(hwnd)
            user32.BringWindowToTop(hwnd)
            return
        try:
            self.window.show()
            self.window.restore()
        except Exception:
            logger.debug("show_window fallback failed", exc_info=True)

    def hide_window(self) -> None:
        if not self.window:
            return
        hwnd = find_main_window()
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 0)  # SW_HIDE
            return
        try:
            self.window.hide()
        except Exception:
            logger.debug("hide_window fallback failed", exc_info=True)

    def toggle_window(self) -> None:
        hwnd = find_main_window()
        if not hwnd:
            self.show_window()
            return
        if ctypes.windll.user32.IsWindowVisible(hwnd):
            self.hide_window()
        else:
            self.show_window()

    def get_window_options(self) -> dict[str, Any]:
        screen_width, screen_height = screen_size()
        saved = self.settings.load().get("window_size") or {}
        current = {
            "width": int(self.window.width if self.window else saved.get("width", DEFAULT_WINDOW_SIZE[0])),
            "height": int(self.window.height if self.window else saved.get("height", DEFAULT_WINDOW_SIZE[1])),
        }
        options = []
        seen = set()
        for width, height, ratio in COMMON_WINDOW_SIZES:
            if width > screen_width or height > screen_height:
                continue
            key = (width, height)
            if key in seen:
                continue
            seen.add(key)
            options.append({"width": width, "height": height, "ratio": ratio})
        if (current["width"], current["height"]) not in seen:
            options.append({
                "width": current["width"], "height": current["height"],
                "ratio": "当前",
            })
        options.sort(key=lambda item: (item["width"] * item["height"], item["width"]))
        return {"current": current, "screen": {"width": screen_width, "height": screen_height}, "options": options}

    def set_window_size(self, width: int, height: int) -> dict[str, Any]:
        options = self.get_window_options()["options"]
        if not any(item["width"] == width and item["height"] == height for item in options):
            raise ValueError("unsupported window size")
        if self.window is None:
            raise RuntimeError("window is not ready")
        self.window.resize(width, height)
        self.settings.set_window_size(width, height)
        return {"ok": True, "window_size": {"width": width, "height": height}}

    def open_in_browser(self) -> None:
        # In a pythonw/tray thread webbrowser.open can resolve no browser and
        # fail silently. Let Windows ShellExecute choose the default browser.
        url = "http://127.0.0.1:8787/"
        try:
            shell32 = ctypes.windll.shell32
            shell32.ShellExecuteW.restype = wintypes.HINSTANCE
            shell32.ShellExecuteW.argtypes = [
                wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR,
                wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_int,
            ]
            result = shell32.ShellExecuteW(None, "open", url, None, None, 1)
            logger.info("ShellExecute browser result=%s url=%s", result, url)
            if result <= 32:
                webbrowser.open(url, new=2)
        except Exception:
            logger.exception("browser open failed")
            try:
                webbrowser.open(url, new=2)
            except Exception:
                logger.exception("webbrowser fallback failed")

    def request_quit(self) -> None:
        if self._exit_requested:
            return
        self._exit_requested = True
        logger.info("full quit requested")
        if self._quit_worker_started:
            return
        self._quit_worker_started = True
        threading.Thread(target=self._quit_worker, name="codex-clock-quit", daemon=True).start()

    def _quit_worker(self) -> None:
        # Do not rely on window.destroy()/WM_CLOSE from a non-UI thread: some
        # pywebview/WebView2 builds ignore both. Hide the window, stop the
        # owned services gracefully, then terminate this process so the window
        # and tray disappear together.
        if self.tray:
            try:
                self.tray.stop()
            except Exception:
                pass
        if self.window:
            try:
                self.window.hide()
            except Exception:
                pass
        try:
            self.manager.shutdown()
        except Exception:
            logger.exception("shutdown during quit failed")
        PID_FILE.unlink(missing_ok=True)
        QUIT_FLAG.unlink(missing_ok=True)
        SHOW_FLAG.unlink(missing_ok=True)
        logger.info("desktop process exiting")
        os._exit(0)

    def _on_closing(self) -> bool:
        if self._exit_requested:
            return True
        behavior = self.settings.load().get("close_behavior", "tray")
        if behavior == "quit":
            self._exit_requested = True
            logger.info("window close configured as full quit")
            return True
        self.hide_window()
        logger.info("window hidden to tray")
        return False


def main(argv: list[str] | None = None) -> int:
    if os.environ.get("CODEX_CLOCK_DESKTOP_DIAG"):
        faulthandler.dump_traceback_later(12, repeat=False)
    parser = argparse.ArgumentParser(description="Codex Clock Windows desktop")
    parser.add_argument("--debug", action="store_true", help="enable pywebview devtools and stderr logging")
    parser.add_argument("--tab", choices=["local", "more", "settings"], default="", help="initial tab (prototype/test)")
    args = parser.parse_args(argv)
    code = DesktopApp(debug=args.debug, tab=args.tab).run()
    # pywebview/pythonnet leaves non-daemon .NET threads after the window
    # closes; cleanup has already run, so exit the process explicitly.
    os._exit(code)


if __name__ == "__main__":
    raise SystemExit(main())
