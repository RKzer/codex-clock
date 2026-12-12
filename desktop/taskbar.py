"""Set the Windows taskbar identity/icon for the pywebview window."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from pathlib import Path

from .native_tray import find_main_window

ROOT = Path(__file__).resolve().parents[1]
ICON = ROOT / "pwa" / "icons" / "codex-clock.ico"
WM_SETICON = 0x0080
ICON_SMALL = 0
ICON_BIG = 1
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010


def set_app_user_model_id() -> None:
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("CodexClock.Desktop")
    except Exception:
        pass


def apply_window_icon() -> None:
    if not ICON.is_file():
        return
    user32 = ctypes.windll.user32
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.SendMessageW.restype = ctypes.c_ssize_t
    user32.LoadImageW.restype = wintypes.HANDLE
    hwnd = find_main_window()
    if not hwnd:
        return
    for size, which in ((16, ICON_SMALL), (32, ICON_BIG)):
        handle = user32.LoadImageW(
            None, str(ICON), IMAGE_ICON, size, size, LR_LOADFROMFILE
        )
        if handle:
            user32.SendMessageW(wintypes.HWND(hwnd), WM_SETICON, which, handle)
