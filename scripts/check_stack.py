"""Print the live stack state for manual verification (no secrets printed)."""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_env() -> dict[str, str]:
    values: dict[str, str] = {}
    path = ROOT / ".env"
    if not path.is_file():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key] = value
    return values


def get(url: str, headers: dict[str, str]) -> tuple[int, dict]:
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, {"detail": exc.read().decode("utf-8", errors="replace")}


def main() -> int:
    env = load_env()
    base = env.get("CODEX_CLOCK_SERVER", "http://127.0.0.1:8787").rstrip("/")
    view = env.get("VIEW_TOKEN", "")
    upload = env.get("UPLOAD_TOKEN", "")
    if not view or not upload:
        print("missing UPLOAD_TOKEN / VIEW_TOKEN in .env", file=sys.stderr)
        return 2

    status_code, health = get(f"{base}/api/v1/health", {})
    print(f"health {status_code}: {json.dumps(health, ensure_ascii=False)}")

    status_code, status = get(f"{base}/api/v1/status", {"X-View-Token": view})
    print(f"status {status_code}: {json.dumps(status, ensure_ascii=False, indent=2)}")

    status_code, providers = get(f"{base}/api/v1/providers", {"X-View-Token": view})
    summary = {
        key: {"status": val.get("status"), "supported": val.get("supported")}
        for key, val in (providers.get("providers") or {}).items()
    }
    print(f"providers {status_code}: {json.dumps(summary, ensure_ascii=False)}")

    status_code, refresh = get(f"{base}/api/v1/refresh", {"Authorization": f"Bearer {upload}"})
    print(f"refresh {status_code}: {json.dumps(refresh, ensure_ascii=False)}")
    return 0 if health.get("status") == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
