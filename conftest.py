"""Test-environment compatibility for restricted Windows sandboxes.

Python 3.14 on Windows applies a restrictive DACL when ``os.mkdir`` is called
with ``mode=0o700`` (as ``tempfile`` and pytest do), which the sandbox then
denies. Forcing the inherited default mode keeps temporary test directories
usable. Production code is not affected.
"""

from __future__ import annotations

import os

if os.name == "nt":
    _real_mkdir = os.mkdir

    def _mkdir(path, mode: int = 0o777, *, dir_fd=None):  # type: ignore[no-untyped-def]
        return _real_mkdir(path, 0o777, dir_fd=dir_fd)

    os.mkdir = _mkdir  # type: ignore[assignment]
