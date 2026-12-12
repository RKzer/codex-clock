"""Windows subprocess helpers with off-screen Win32 Desktop isolation.

Why this exists:
Even when a child CLI (``codex.exe`` or ``agy.exe``) is launched with
``CREATE_NO_WINDOW`` and ``SW_HIDE``, any grandchild console process it spawns
(or Windows 11 DWM / AppX console host activation) can still flash a ghost
titlebar frame on the visible desktop.

Spawning the child onto a private off-screen Win32 Desktop
(``WinSta0\\CodexClockHidden`` via ``CreateDesktopW`` + ``STARTUPINFOW.lpDesktop``)
traps the child *and* all of its descendants off-screen so zero pixels or
titlebars can ever appear on the user's desktop. When the current session
cannot create a desktop (e.g. non-Windows or restricted Low Integrity sandbox),
it transparently falls back to ``subprocess`` with ``CREATE_NO_WINDOW`` and
``SW_HIDE``.
"""

from __future__ import annotations

import atexit
import ctypes
from ctypes import wintypes
import io
import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger("codex_clock.winproc")

CREATE_NO_WINDOW = 0x08000000
CREATE_UNICODE_ENVIRONMENT = 0x00000400
STARTF_USESHOWWINDOW = 0x00000001
STARTF_USESTDHANDLES = 0x00000100
SW_HIDE = 0
WAIT_OBJECT_0 = 0x00000000
WAIT_TIMEOUT = 0x00000102
STILL_ACTIVE = 259
HANDLE_FLAG_INHERIT = 0x00000001
INFINITE = 0xFFFFFFFF

_HIDDEN_DESKTOP_NAME = "CodexClockHidden"
_HIDDEN_DESKTOP_QUALIFIED = f"WinSta0\\{_HIDDEN_DESKTOP_NAME}"
_DESKTOP_ACCESS = 0x10000000  # GENERIC_ALL

_desktop_lock = threading.Lock()
_desktop_checked = False
_desktop_handle: int | None = None
_desktop_usable = False


class _SecurityAttributes(ctypes.Structure):
    _fields_ = [
        ("nLength", wintypes.DWORD),
        ("lpSecurityDescriptor", ctypes.c_void_p),
        ("bInheritHandle", wintypes.BOOL),
    ]


class _StartupInfoW(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("lpReserved", wintypes.LPWSTR),
        ("lpDesktop", wintypes.LPWSTR),
        ("lpTitle", wintypes.LPWSTR),
        ("dwX", wintypes.DWORD),
        ("dwY", wintypes.DWORD),
        ("dwXSize", wintypes.DWORD),
        ("dwYSize", wintypes.DWORD),
        ("dwXCountChars", wintypes.DWORD),
        ("dwYCountChars", wintypes.DWORD),
        ("dwFillAttribute", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("wShowWindow", wintypes.WORD),
        ("cbReserved2", wintypes.WORD),
        ("lpReserved2", ctypes.c_void_p),
        ("hStdInput", wintypes.HANDLE),
        ("hStdOutput", wintypes.HANDLE),
        ("hStdError", wintypes.HANDLE),
    ]


class _ProcessInformation(ctypes.Structure):
    _fields_ = [
        ("hProcess", wintypes.HANDLE),
        ("hThread", wintypes.HANDLE),
        ("dwProcessId", wintypes.DWORD),
        ("dwThreadId", wintypes.DWORD),
    ]


def _win32_apis() -> tuple[Any, Any]:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32 = ctypes.WinDLL("user32", use_last_error=True)

    kernel32.CreatePipe.argtypes = [
        ctypes.POINTER(wintypes.HANDLE),
        ctypes.POINTER(wintypes.HANDLE),
        ctypes.POINTER(_SecurityAttributes),
        wintypes.DWORD,
    ]
    kernel32.CreatePipe.restype = wintypes.BOOL

    kernel32.SetHandleInformation.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD]
    kernel32.SetHandleInformation.restype = wintypes.BOOL

    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    kernel32.CreateProcessW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.LPWSTR,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.BOOL,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.LPCWSTR,
        ctypes.POINTER(_StartupInfoW),
        ctypes.POINTER(_ProcessInformation),
    ]
    kernel32.CreateProcessW.restype = wintypes.BOOL

    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD

    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetExitCodeProcess.restype = wintypes.BOOL

    kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel32.TerminateProcess.restype = wintypes.BOOL

    user32.CreateDesktopW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
    ]
    user32.CreateDesktopW.restype = wintypes.HANDLE

    user32.CloseDesktop.argtypes = [wintypes.HANDLE]
    user32.CloseDesktop.restype = wintypes.BOOL

    return kernel32, user32


def _build_env_block(env: dict[str, str] | None) -> ctypes.Array[ctypes.c_wchar] | None:
    if env is None:
        return None
    items = [f"{k}={v}" for k, v in env.items() if k and "=" not in k]
    block = "\0".join(items) + "\0\0"
    return ctypes.create_unicode_buffer(block)


def _close_handle_quiet(kernel32: Any, handle: int | None) -> None:
    if handle:
        try:
            kernel32.CloseHandle(handle)
        except Exception:
            pass


class Win32HiddenProcess:
    """Minimal Popen-compatible process backed by CreateProcessW + lpDesktop."""

    def __init__(
        self,
        command: list[str],
        *,
        cwd: Path | str | None = None,
        env: dict[str, str] | None = None,
        desktop: str | None = None,
        need_stdin: bool = True,
    ) -> None:
        import msvcrt

        self._kernel32, _ = _win32_apis()
        self.returncode: int | None = None
        self.pid: int = 0
        self._hprocess: int = 0
        self.stdin: io.TextIOWrapper | None = None
        self.stdout: io.TextIOWrapper | None = None
        self.stderr: io.TextIOWrapper | None = None

        sa = _SecurityAttributes()
        sa.nLength = ctypes.sizeof(_SecurityAttributes)
        sa.lpSecurityDescriptor = None
        sa.bInheritHandle = True

        in_r = wintypes.HANDLE()
        in_w = wintypes.HANDLE()
        out_r = wintypes.HANDLE()
        out_w = wintypes.HANDLE()
        err_r = wintypes.HANDLE()
        err_w = wintypes.HANDLE()

        child_handles: list[int] = []
        parent_handles: list[int] = []
        try:
            if not self._kernel32.CreatePipe(ctypes.byref(in_r), ctypes.byref(in_w), ctypes.byref(sa), 0):
                raise ctypes.WinError(ctypes.get_last_error())
            child_handles.append(in_r.value)
            parent_handles.append(in_w.value)
            self._kernel32.SetHandleInformation(in_w, HANDLE_FLAG_INHERIT, 0)

            if not self._kernel32.CreatePipe(ctypes.byref(out_r), ctypes.byref(out_w), ctypes.byref(sa), 0):
                raise ctypes.WinError(ctypes.get_last_error())
            child_handles.append(out_w.value)
            parent_handles.append(out_r.value)
            self._kernel32.SetHandleInformation(out_r, HANDLE_FLAG_INHERIT, 0)

            if not self._kernel32.CreatePipe(ctypes.byref(err_r), ctypes.byref(err_w), ctypes.byref(sa), 0):
                raise ctypes.WinError(ctypes.get_last_error())
            child_handles.append(err_w.value)
            parent_handles.append(err_r.value)
            self._kernel32.SetHandleInformation(err_r, HANDLE_FLAG_INHERIT, 0)

            si = _StartupInfoW()
            si.cb = ctypes.sizeof(_StartupInfoW)
            si.dwFlags = STARTF_USESHOWWINDOW | STARTF_USESTDHANDLES
            si.wShowWindow = SW_HIDE
            si.lpDesktop = desktop
            si.hStdInput = in_r
            si.hStdOutput = out_w
            si.hStdError = err_w

            pi = _ProcessInformation()
            cmdline = ctypes.create_unicode_buffer(subprocess.list2cmdline([str(x) for x in command]))
            env_buf = _build_env_block(env)
            flags = CREATE_NO_WINDOW | (CREATE_UNICODE_ENVIRONMENT if env_buf is not None else 0)
            cwd_str = str(cwd) if cwd is not None else None

            ok = self._kernel32.CreateProcessW(
                None,
                cmdline,
                None,
                None,
                True,
                flags,
                ctypes.cast(env_buf, ctypes.c_void_p) if env_buf is not None else None,
                cwd_str,
                ctypes.byref(si),
                ctypes.byref(pi),
            )
            if not ok:
                raise ctypes.WinError(ctypes.get_last_error())

            self._hprocess = pi.hProcess
            self.pid = int(pi.dwProcessId)
            _close_handle_quiet(self._kernel32, pi.hThread)
        except Exception:
            for h in child_handles + parent_handles:
                _close_handle_quiet(self._kernel32, h)
            raise

        for h in child_handles:
            _close_handle_quiet(self._kernel32, h)

        if need_stdin:
            fd_in = msvcrt.open_osfhandle(in_w.value, os.O_WRONLY)
            self.stdin = os.fdopen(fd_in, "w", encoding="utf-8", errors="replace", buffering=1)
        else:
            _close_handle_quiet(self._kernel32, in_w.value)

        fd_out = msvcrt.open_osfhandle(out_r.value, os.O_RDONLY)
        self.stdout = os.fdopen(fd_out, "r", encoding="utf-8", errors="replace", buffering=1)

        fd_err = msvcrt.open_osfhandle(err_r.value, os.O_RDONLY)
        self.stderr = os.fdopen(fd_err, "r", encoding="utf-8", errors="replace", buffering=1)

    def poll(self) -> int | None:
        if self.returncode is not None:
            return self.returncode
        if not self._hprocess:
            return self.returncode
        res = self._kernel32.WaitForSingleObject(self._hprocess, 0)
        if res == WAIT_OBJECT_0:
            code = wintypes.DWORD(0)
            if self._kernel32.GetExitCodeProcess(self._hprocess, ctypes.byref(code)):
                self.returncode = int(code.value)
            else:
                self.returncode = 0
            self._close_process_handle()
            return self.returncode
        return None

    def wait(self, timeout: float | None = None) -> int:
        if self.returncode is not None:
            return self.returncode
        ms = INFINITE if timeout is None else max(0, int(timeout * 1000))
        res = self._kernel32.WaitForSingleObject(self._hprocess, ms)
        if res == WAIT_TIMEOUT:
            raise subprocess.TimeoutExpired(cmd="hidden-process", timeout=timeout or 0)
        code = wintypes.DWORD(0)
        if self._kernel32.GetExitCodeProcess(self._hprocess, ctypes.byref(code)):
            self.returncode = int(code.value)
        else:
            self.returncode = 0
        self._close_process_handle()
        return self.returncode

    def terminate(self) -> None:
        if self._hprocess and self.returncode is None:
            self._kernel32.TerminateProcess(self._hprocess, 1)

    def kill(self) -> None:
        self.terminate()

    def _close_process_handle(self) -> None:
        if self._hprocess:
            _close_handle_quiet(self._kernel32, self._hprocess)
            self._hprocess = 0

    def __del__(self) -> None:
        self._close_process_handle()


def _cleanup_hidden_desktop() -> None:
    global _desktop_handle
    if _desktop_handle:
        try:
            _, user32 = _win32_apis()
            user32.CloseDesktop(_desktop_handle)
        except Exception:
            pass
        _desktop_handle = None


def _get_hidden_desktop_name() -> str | None:
    """Create and self-test the private off-screen Win32 Desktop once per process."""
    global _desktop_checked, _desktop_handle, _desktop_usable
    if os.name != "nt":
        return None
    if os.environ.get("CODEX_CLOCK_DISABLE_HIDDEN_DESKTOP") == "1":
        return None
    with _desktop_lock:
        if _desktop_checked:
            return _HIDDEN_DESKTOP_QUALIFIED if _desktop_usable else None
        _desktop_checked = True
        try:
            _, user32 = _win32_apis()
            handle = user32.CreateDesktopW(_HIDDEN_DESKTOP_NAME, None, None, 0, _DESKTOP_ACCESS, None)
            if not handle:
                return None
            _desktop_handle = handle
            atexit.register(_cleanup_hidden_desktop)

            # Quick self-test to prove child processes start and pipe stdout cleanly.
            probe = Win32HiddenProcess(
                [sys.executable, "-c", "print('ok')"],
                desktop=_HIDDEN_DESKTOP_QUALIFIED,
                need_stdin=False,
            )
            out = probe.stdout.read() if probe.stdout else ""
            if probe.stdout:
                probe.stdout.close()
            if probe.stderr:
                probe.stderr.close()
            code = probe.wait(timeout=5)
            if code == 0 and out.strip() == "ok":
                _desktop_usable = True
                logger.info("hidden Win32 desktop active: %s", _HIDDEN_DESKTOP_QUALIFIED)
                return _HIDDEN_DESKTOP_QUALIFIED
            logger.info("hidden Win32 desktop self-test failed (code=%s); using CREATE_NO_WINDOW fallback", code)
        except Exception as exc:
            logger.info("hidden Win32 desktop unavailable (%s); using CREATE_NO_WINDOW fallback", exc)
            _cleanup_hidden_desktop()
        return None


def hidden_subprocess_kwargs() -> dict[str, Any]:
    """Return safe fallback subprocess kwargs that suppress console windows on Windows."""
    if os.name != "nt":
        return {}
    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startupinfo.wShowWindow = SW_HIDE
    return {
        "startupinfo": startupinfo,
        "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0),
    }


def popen_hidden(
    command: list[str],
    *,
    cwd: Path | str | None = None,
    env: dict[str, str] | None = None,
) -> Any:
    """Launch a long-lived child process with stdio pipes and zero visible windows."""
    desktop = _get_hidden_desktop_name()
    if desktop:
        try:
            return Win32HiddenProcess(command, cwd=cwd, env=env, desktop=desktop, need_stdin=True)
        except OSError:
            pass
    return subprocess.Popen(
        command,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        cwd=str(cwd) if cwd else None,
        env=env,
        **hidden_subprocess_kwargs(),
    )


def run_hidden(
    command: list[str],
    *,
    timeout: float = 30.0,
    cwd: Path | str | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run a short-lived CLI command and capture UTF-8 stdout/stderr with zero visible windows."""
    desktop = _get_hidden_desktop_name()
    if desktop:
        try:
            proc = Win32HiddenProcess(command, cwd=cwd, env=env, desktop=desktop, need_stdin=False)
            out_chunks: list[str] = []
            err_chunks: list[str] = []

            def _drain(stream: io.TextIOWrapper | None, target: list[str]) -> None:
                if not stream:
                    return
                try:
                    target.append(stream.read())
                finally:
                    try:
                        stream.close()
                    except OSError:
                        pass

            t_out = threading.Thread(target=_drain, args=(proc.stdout, out_chunks), daemon=True)
            t_err = threading.Thread(target=_drain, args=(proc.stderr, err_chunks), daemon=True)
            t_out.start()
            t_err.start()
            try:
                returncode = proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                proc.kill()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    pass
                t_out.join(timeout=1)
                t_err.join(timeout=1)
                raise subprocess.TimeoutExpired(command, timeout, output="".join(out_chunks), stderr="".join(err_chunks))
            t_out.join(timeout=2)
            t_err.join(timeout=2)
            return subprocess.CompletedProcess(
                args=command,
                returncode=returncode,
                stdout="".join(out_chunks),
                stderr="".join(err_chunks),
            )
        except OSError:
            pass

    return subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        cwd=str(cwd) if cwd else None,
        env=env,
        **hidden_subprocess_kwargs(),
    )
