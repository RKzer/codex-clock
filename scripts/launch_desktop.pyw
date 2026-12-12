"""Windowless Python launcher for Codex Clock desktop.

Invoked directly by ``Start Codex Clock.vbs`` via ``pythonw.exe`` so Windows
never launches a console ``powershell.exe`` during normal startup (eliminating
the 1-frame transparent titlebar flash and cutting startup latency).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENV_DIR = ROOT / ".venv"
VENV_PYTHON = VENV_DIR / "Scripts" / "python.exe"
VENV_PYTHONW = VENV_DIR / "Scripts" / "pythonw.exe"
VENV_SITE = VENV_DIR / "Lib" / "site-packages"
PID_FILE = ROOT / ".runtime" / "desktop-app.pid"
SHOW_FLAG = ROOT / ".runtime" / "desktop.show"


def _fallback_powershell() -> int:
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 0
    subprocess.Popen(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(ROOT / "scripts" / "start_desktop.ps1"),
        ],
        cwd=str(ROOT),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        startupinfo=si,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return 0


def _pick_runtime_pythonw() -> tuple[Path, str]:
    sys.path.insert(0, str(ROOT))
    from desktop.integrity import LOW_INTEGRITY, integrity_rid

    # Check whether .venv python carries a Low Integrity label (e.g. sandbox-created venv).
    venv_is_low = False
    if VENV_PYTHONW.is_file():
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0
        try:
            env = dict(os.environ)
            env["PYTHONPATH"] = str(ROOT)
            res = subprocess.run(
                [
                    str(VENV_PYTHONW),
                    "-c",
                    "from desktop.integrity import integrity_rid, LOW_INTEGRITY; print('low' if integrity_rid() == LOW_INTEGRITY else 'ok')",
                ],
                capture_output=True,
                text=True,
                timeout=5,
                env=env,
                startupinfo=si,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            venv_is_low = res.stdout.strip() == "low"
        except Exception:
            venv_is_low = False

    if not venv_is_low and VENV_PYTHONW.is_file():
        return VENV_PYTHONW, str(ROOT)

    # Use medium-integrity system pythonw.exe + venv site-packages.
    if integrity_rid() != LOW_INTEGRITY:
        cur = Path(sys.executable)
        cur_w = cur.with_name("pythonw.exe")
        if cur_w.is_file():
            return cur_w, f"{ROOT};{VENV_SITE}"

    found = shutil.which("pythonw") or shutil.which("python")
    if found:
        p = Path(found)
        pw = p.with_name("pythonw.exe")
        return (pw if pw.is_file() else p), f"{ROOT};{VENV_SITE}"
    return VENV_PYTHONW, str(ROOT)


def main() -> int:
    # First-run setup (missing .venv or desktop packages) delegates silently to start_desktop.ps1.
    deps_ready = (
        VENV_PYTHONW.is_file()
        and (VENV_SITE / "webview").is_dir()
        and (VENV_SITE / "pystray").is_dir()
        and (VENV_SITE / "PIL").is_dir()
    )
    if not deps_ready:
        return _fallback_powershell()

    exe, pythonpath = _pick_runtime_pythonw()
    env = dict(os.environ)
    env["PYTHONPATH"] = pythonpath
    runtime_py = exe.with_name("python.exe")
    if runtime_py.is_file():
        env["CODEX_CLOCK_RUNTIME_PYTHON"] = str(runtime_py)

    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 0
    subprocess.Popen(
        [str(exe), "-m", "desktop.app"],
        cwd=str(ROOT),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        startupinfo=si,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
