"""Single-instance protection for the Windows desktop process."""

from __future__ import annotations

import ctypes
from ctypes import wintypes

ERROR_ALREADY_EXISTS = 183


class SingleInstance:
    def __init__(self, name: str = r"Local\CodexClockDesktop") -> None:
        self._handle = None
        self.already_running = False
        if not hasattr(ctypes, "windll"):
            return
        kernel32 = ctypes.windll.kernel32
        kernel32.SetLastError(0)
        handle = kernel32.CreateMutexW(None, wintypes.BOOL(False), name)
        if not handle:
            raise OSError("CreateMutexW failed")
        self._handle = handle
        self.already_running = kernel32.GetLastError() == ERROR_ALREADY_EXISTS

    def close(self) -> None:
        if self._handle and hasattr(ctypes, "windll"):
            ctypes.windll.kernel32.CloseHandle(self._handle)
            self._handle = None

    def __enter__(self) -> "SingleInstance":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
