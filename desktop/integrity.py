"""Integrity-level check for the Windows desktop process."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import subprocess
import sys

LOW_INTEGRITY = 0x1000
MEDIUM_INTEGRITY = 0x2000
HIGH_INTEGRITY = 0x3000

_TOKEN_QUERY = 0x0008
_TOKEN_INTEGRITY_LEVEL = 25


class _SidAndAttributes(ctypes.Structure):
    _fields_ = [("Sid", ctypes.c_void_p), ("Attributes", wintypes.DWORD)]


class _TokenMandatoryLabel(ctypes.Structure):
    _fields_ = [("Label", _SidAndAttributes)]


def _integrity_rid_win32() -> int | None:
    """Query the current process token integrity RID without spawning any subprocess."""
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    advapi32.OpenProcessToken.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.HANDLE),
    ]
    advapi32.OpenProcessToken.restype = wintypes.BOOL
    advapi32.GetTokenInformation.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    advapi32.GetTokenInformation.restype = wintypes.BOOL
    advapi32.GetSidSubAuthorityCount.argtypes = [ctypes.c_void_p]
    advapi32.GetSidSubAuthorityCount.restype = ctypes.POINTER(ctypes.c_ubyte)
    advapi32.GetSidSubAuthority.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    advapi32.GetSidSubAuthority.restype = ctypes.POINTER(wintypes.DWORD)

    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), _TOKEN_QUERY, ctypes.byref(token)):
        return None
    try:
        needed = wintypes.DWORD(0)
        advapi32.GetTokenInformation(token, _TOKEN_INTEGRITY_LEVEL, None, 0, ctypes.byref(needed))
        if not needed.value:
            return None
        buffer = ctypes.create_string_buffer(needed.value)
        if not advapi32.GetTokenInformation(
            token, _TOKEN_INTEGRITY_LEVEL, buffer, needed, ctypes.byref(needed)
        ):
            return None
        label = ctypes.cast(buffer, ctypes.POINTER(_TokenMandatoryLabel)).contents
        count_ptr = advapi32.GetSidSubAuthorityCount(label.Label.Sid)
        if not count_ptr or count_ptr.contents.value == 0:
            return None
        rid_ptr = advapi32.GetSidSubAuthority(label.Label.Sid, count_ptr.contents.value - 1)
        return int(rid_ptr.contents.value)
    finally:
        kernel32.CloseHandle(token)


def integrity_rid() -> int | None:
    """Return the process integrity RID without flashing a console window."""
    if sys.platform != "win32":
        return None
    try:
        rid = _integrity_rid_win32()
        if rid is not None:
            return rid
    except Exception:
        pass

    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startupinfo.wShowWindow = 0
    try:
        output = subprocess.run(
            ["whoami", "/groups"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            startupinfo=startupinfo,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    if "S-1-16-4096" in output:
        return LOW_INTEGRITY
    if "S-1-16-8192" in output:
        return MEDIUM_INTEGRITY
    if "S-1-16-12288" in output:
        return HIGH_INTEGRITY
    return None
