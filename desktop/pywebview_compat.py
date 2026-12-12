"""Runtime compatibility shim for pywebview 6.2.1 on Python.NET/coreclr.

pywebview's WinForms backend imports a Vista folder-picker helper at module import
time.  That helper relies on COM types that are not exposed in the .NET
WindowsDesktop runtime used by Python.NET 3.2 on this machine.  The desktop
prototype never uses a folder-picker dialog, so replace only that class before
pywebview imports the backend.
"""

from __future__ import annotations

import sys
import types
from pathlib import Path


def patch_winforms() -> None:
    import webview

    path = Path(webview.__file__).resolve().parent / "platforms" / "winforms.py"
    source = path.read_text(encoding="utf-8")
    start = source.find("class OpenFolderDialog:")
    end = source.find("_main_window_created =", start)
    if start < 0 or end < 0:
        raise RuntimeError("unsupported pywebview winforms.py layout")
    stub = (
        "class OpenFolderDialog:\n"
        "    @classmethod\n"
        "    def show(cls, parent=None, initialDirectory=None, allow_multiple=False, title=None):\n"
        "        return None\n\n\n"
    )
    patched = source[:start] + stub + source[end:]

    module = types.ModuleType("webview.platforms.winforms")
    module.__file__ = str(path)
    module.__package__ = "webview.platforms"
    exec(compile(patched, str(path), "exec"), module.__dict__)
    sys.modules["webview.platforms.winforms"] = module
