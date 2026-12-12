"""Native Win32 notification-area icon for Codex Clock.

pystray's Windows backend was evaluated first, but on this Windows 11 build its
Shell_NotifyIcon(NIM_ADD) returned 0 silently. This small native implementation
owns the NOTIFYICONDATAW lifecycle directly and provides the same three actions.
"""

from __future__ import annotations

import ctypes
import threading
from ctypes import wintypes
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
ICON_PATH = ROOT / "pwa" / "icons" / "codex-clock.ico"

WM_APP = 0x8000
WM_TRAY = WM_APP + 1
WM_CLOSE = 0x0010
WM_DESTROY = 0x0002
WM_COMMAND = 0x0111
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
NIM_ADD = 0
NIM_MODIFY = 1
NIM_DELETE = 2
NIM_SETVERSION = 4
NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004
NIF_INFO = 0x00000010
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x00000010
LR_DEFAULTSIZE = 0x00000040
MF_STRING = 0x00000000
MF_GRAYED = 0x00000001
MF_SEPARATOR = 0x00000800
TPM_RETURNCMD = 0x0100
TPM_RIGHTBUTTON = 0x0002
MENU_SHOW = 1
MENU_BROWSER = 2
MENU_EXIT = 3
NOTIFYICON_VERSION_4 = 4

LRESULT = ctypes.c_ssize_t
HANDLE = ctypes.c_void_p
HICON = ctypes.c_void_p
HINSTANCE = ctypes.c_void_p
HCURSOR = ctypes.c_void_p
HBRUSH = ctypes.c_void_p
HMENU = ctypes.c_void_p
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", HINSTANCE),
        ("hIcon", HICON),
        ("hCursor", HCURSOR),
        ("hbrBackground", HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
        ("hIconSm", HICON),
    ]


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", HICON),
        ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256),
        ("uVersion", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
        ("guidItem", GUID),
        ("hBalloonIcon", HICON),
    ]


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", wintypes.POINT),
    ]


user32 = ctypes.WinDLL("user32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

user32.DefWindowProcW.restype = LRESULT
user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.RegisterClassExW.restype = wintypes.ATOM
user32.CreateWindowExW.restype = wintypes.HWND
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL
user32.FindWindowW.restype = wintypes.HWND
user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.CreateWindowExW.argtypes = [
    wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.HWND, HMENU, HINSTANCE, ctypes.c_void_p,
]
user32.LoadImageW.restype = HANDLE
user32.LoadImageW.argtypes = [HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.CreatePopupMenu.restype = HMENU
user32.AppendMenuW.argtypes = [HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
user32.TrackPopupMenu.restype = wintypes.UINT
user32.TrackPopupMenu.argtypes = [HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, ctypes.c_void_p]
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.GetMessageW.argtypes = [ctypes.POINTER(MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.RegisterWindowMessageW.restype = wintypes.UINT
user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
user32.DestroyWindow.argtypes = [wintypes.HWND]
user32.TranslateMessage.argtypes = [ctypes.POINTER(MSG)]
user32.DispatchMessageW.restype = LRESULT
user32.DispatchMessageW.argtypes = [ctypes.POINTER(MSG)]
user32.DestroyMenu.argtypes = [HMENU]
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.GetCursorPos.restype = wintypes.BOOL
user32.PostQuitMessage.argtypes = [ctypes.c_int]
kernel32.GetModuleHandleW.restype = HINSTANCE
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
shell32.Shell_NotifyIconW.restype = wintypes.BOOL
kernel32.GetCurrentProcessId.restype = wintypes.DWORD


def find_main_window() -> int:
    """Find this process's pywebview main window, not an Explorer tab proxy."""
    pid = kernel32.GetCurrentProcessId()
    found = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def callback(hwnd, lparam):
        process_id = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(process_id))
        if process_id.value != pid:
            return True
        title = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, title, 256)
        if title.value == "Codex Clock":
            found.append(hwnd)
            return False
        return True

    user32.EnumWindows(WNDENUMPROC(callback), 0)
    return int(found[0]) if found else 0


class NativeTray:
    def __init__(
        self,
        on_show: Callable[[], None],
        on_open_browser: Callable[[], None],
        on_quit: Callable[[], None],
    ) -> None:
        self._on_show = on_show
        self._on_open_browser = on_open_browser
        self._on_quit = on_quit
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._stop = threading.Event()
        self._hwnd = None
        self._hicon = None
        self._menu = None
        self._status = "正在启动"
        self._healthy = True
        self._class_name = f"CodexClockTray-{id(self)}"
        self._wndproc_ref = WNDPROC(self._wndproc)
        self._taskbar_created = user32.RegisterWindowMessageW("TaskbarCreated")
        self._error: str | None = None

    # --------------------------------------------------------- public API
    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="codex-clock-tray", daemon=True)
        self._thread.start()
        if not self._ready.wait(5):
            raise RuntimeError("tray window did not initialize")
        if self._error:
            raise RuntimeError(self._error)

    def set_status(self, text: str, healthy: bool) -> None:
        self._status = text
        self._healthy = healthy
        if self._hwnd and self._hicon:
            self._add_or_modify(NIM_MODIFY, NIF_TIP)
            self._update_menu()

    def stop(self) -> None:
        self._stop.set()
        if self._hwnd:
            try:
                user32.PostMessageW(self._hwnd, WM_CLOSE, 0, 0)
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3)

    # ------------------------------------------------------------- thread
    def _run(self) -> None:
        try:
            hinstance = kernel32.GetModuleHandleW(None)
            wc = WNDCLASSEXW()
            wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
            wc.lpfnWndProc = self._wndproc_ref
            wc.hInstance = hinstance
            wc.lpszClassName = self._class_name
            if not user32.RegisterClassExW(ctypes.byref(wc)):
                raise ctypes.WinError(ctypes.get_last_error())
            # A 1x1 off-screen tool window can become foreground; a truly
            # hidden 0x0 owner causes TrackPopupMenu to stop tracking mouse
            # hover after the first item.
            self._hwnd = user32.CreateWindowExW(
                0x00000080,  # WS_EX_TOOLWINDOW
                self._class_name, "Codex Clock Tray", 0x80000000,
                -32000, -32000, 1, 1, None, None, hinstance, None,
            )
            if not self._hwnd:
                raise ctypes.WinError(ctypes.get_last_error())
            self._hicon = user32.LoadImageW(None, str(ICON_PATH), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
            if not self._hicon:
                raise ctypes.WinError(ctypes.get_last_error())
            user32.ShowWindow(self._hwnd, 4)  # SW_SHOWNOACTIVATE
            if not self._add_or_modify(NIM_ADD, NIF_MESSAGE | NIF_ICON | NIF_TIP):
                raise RuntimeError(f"Shell_NotifyIcon(NIM_ADD) failed (error {ctypes.get_last_error()})")
            self._update_menu()
            self._ready.set()
            msg = MSG()
            while not self._stop.is_set() and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        except Exception as exc:  # noqa: BLE001 - report to main thread
            self._error = str(exc)
            self._ready.set()
        finally:
            if self._hwnd:
                nid = self._nid(0)
                shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
                user32.DestroyWindow(self._hwnd)
                self._hwnd = None

    def _nid(self, flags: int) -> NOTIFYICONDATAW:
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self._hwnd
        nid.uID = 1
        nid.uFlags = flags
        nid.uCallbackMessage = WM_TRAY
        nid.hIcon = self._hicon
        nid.szTip = f"Codex Clock — {self._status}"[:127]
        return nid

    def _add_or_modify(self, action: int, flags: int) -> bool:
        nid = self._nid(flags)
        return bool(shell32.Shell_NotifyIconW(action, ctypes.byref(nid)))

    def _update_menu(self) -> None:
        if not self._hwnd:
            return
        if self._menu:
            user32.DestroyMenu(self._menu)
        self._menu = user32.CreatePopupMenu()
        user32.AppendMenuW(self._menu, MF_STRING, MENU_SHOW, "显示主窗口")
        user32.AppendMenuW(self._menu, MF_STRING | MF_GRAYED, 0, f"状态：{self._status}")
        user32.AppendMenuW(self._menu, MF_STRING, MENU_BROWSER, "在浏览器中打开")
        user32.AppendMenuW(self._menu, MF_SEPARATOR, 0, None)
        user32.AppendMenuW(self._menu, MF_STRING, MENU_EXIT, "退出 Codex Clock")

    def _wndproc(self, hwnd, msg, wparam, lparam):
        try:
            if msg == WM_TRAY:
                event = lparam & 0xFFFF
                if event in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                    self._on_show()
                elif event in (WM_RBUTTONUP, 0x007B):  # WM_CONTEXTMENU
                    self._show_menu()
                return 0
            if msg == self._taskbar_created:
                if self._hicon:
                    self._add_or_modify(NIM_ADD, NIF_MESSAGE | NIF_ICON | NIF_TIP)
                return 0
            if msg == WM_CLOSE:
                user32.DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0
        except Exception:
            pass
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _show_menu(self) -> None:
        if not self._menu or not self._hwnd:
            return
        # TrackPopupMenu and its owner must belong to the same thread. Using
        # the pywebview main window here (another UI thread) made right-click
        # fail while the window existed and made hover freeze after hiding.
        owner = self._hwnd
        user32.SetForegroundWindow(self._hwnd)
        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        command = user32.TrackPopupMenu(
            self._menu, TPM_RETURNCMD | TPM_RIGHTBUTTON,
            pt.x, pt.y, 0, owner, None,
        )
        user32.PostMessageW(self._hwnd, 0, 0, 0)
        if command == MENU_SHOW:
            self._on_show()
        elif command == MENU_BROWSER:
            self._on_open_browser()
        elif command == MENU_EXIT:
            self._on_quit()
