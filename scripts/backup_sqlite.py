"""Create a consistent SQLite snapshot for Codex Clock backups.

Uses the sqlite3 online backup API so a running backend does not produce a
half-written database copy. Reads no .env and prints no tokens.
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: backup_sqlite.py <source.sqlite3> <destination.sqlite3>", file=sys.stderr)
        return 2
    source = Path(sys.argv[1])
    destination = Path(sys.argv[2])
    if not source.is_file():
        print(json.dumps({"ok": False, "error": "source database not found", "path": str(source)}))
        return 2
    destination.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(str(source), timeout=10)
    dst = sqlite3.connect(str(destination), timeout=10)
    try:
        src.backup(dst)
        dst.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        check = dst.execute("PRAGMA integrity_check").fetchone()
        if not check or check[0] != "ok":
            raise RuntimeError(f"integrity_check failed: {check!r}")
        count = dst.execute("SELECT COUNT(*) FROM status_snapshot").fetchone()[0]
    finally:
        dst.close()
        src.close()
    print(json.dumps({
        "ok": True,
        "source": str(source),
        "destination": str(destination),
        "bytes": destination.stat().st_size,
        "status_rows": count,
        "integrity": "ok",
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
