"""Create a local .env with strong random tokens if one does not exist."""

from __future__ import annotations

import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".env"

TEMPLATE = """# Local configuration. DO NOT COMMIT.
UPLOAD_TOKEN={upload}
VIEW_TOKEN={view}
CODEX_CLOCK_SERVER=http://127.0.0.1:8787
CODEX_CLOCK_DB=data/codex_clock.sqlite3
CODEX_CLOCK_STATE_DIR=.runtime/collector-state
STALE_AFTER_SECONDS=900
# Optional DeepSeek API balance key (backend-only, read-only):
# DEEPSEEK_BALANCE_API_KEY=
DEEPSEEK_REFRESH_SECONDS=300
DEEPSEEK_TIMEOUT_SECONDS=10
"""


def main() -> int:
    if ENV.exists():
        print(f"{ENV} already exists; left untouched")
        return 0
    ENV.write_text(
        TEMPLATE.format(
            upload=secrets.token_urlsafe(32),
            view=secrets.token_urlsafe(32),
        ),
        encoding="utf-8",
    )
    print(f"wrote {ENV}")
    print("Read VIEW_TOKEN from that file and type it into the PWA.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
