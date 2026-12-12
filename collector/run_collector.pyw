"""Windowless launcher used by the Windows sign-in (autostart) entry."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from codex_clock_collector.cli import main  # noqa: E402

if __name__ == "__main__":
    try:
        sys.exit(main(["run"]))
    except Exception:  # noqa: BLE001 - pythonw has no console; record it and exit
        logging.getLogger("codex_clock").exception("collector launcher crashed")
        sys.exit(1)
