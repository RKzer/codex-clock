"""Spawn a background process on Windows with CREATE_NO_WINDOW + SW_HIDE.

Unlike PowerShell ``Start-Process -WindowStyle Hidden`` on a console binary
(such as ``caddy.exe``), ``CREATE_NO_WINDOW`` prevents Windows from allocating
a conhost/DWM frame at all, eliminating the 1-frame transparent titlebar flash.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Spawn a completely windowless background process.")
    parser.add_argument("--cwd", required=True)
    parser.add_argument("--stdout", required=True)
    parser.add_argument("--stderr", required=True)
    parser.add_argument("cmd", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)

    cmd = list(args.cmd)
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        print("missing command", file=sys.stderr)
        return 2

    out_path = Path(args.stdout)
    err_path = Path(args.stderr)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    err_path.parent.mkdir(parents=True, exist_ok=True)

    kwargs: dict[str, object] = {}
    if os.name == "nt":
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0
        kwargs["startupinfo"] = si
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    with out_path.open("wb") as out_f, err_path.open("wb") as err_f:
        proc = subprocess.Popen(
            cmd,
            cwd=args.cwd,
            stdin=subprocess.DEVNULL,
            stdout=out_f,
            stderr=err_f,
            close_fds=True,
            **kwargs,
        )
    print(proc.pid)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
