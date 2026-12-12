"""A fake `codex app-server` speaking the same stdio JSON-RPC subset."""

from __future__ import annotations

import json
import sys
from pathlib import Path

FIXTURE = Path(__file__).with_name("rate_limits.json")
MODE = "ok"
for index, arg in enumerate(sys.argv):
    if arg == "--mode" and index + 1 < len(sys.argv):
        MODE = sys.argv[index + 1]


def emit(payload: dict) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


if MODE == "crash":
    sys.stderr.write("fake app-server crashed during startup\n")
    sys.stderr.flush()
    raise SystemExit(3)

data = json.loads(FIXTURE.read_text(encoding="utf-8"))
if MODE == "logged_out":
    data = {}

for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    try:
        message = json.loads(line)
    except json.JSONDecodeError:
        continue
    if "id" not in message:
        continue  # initialized notification
    method = message.get("method")
    if method == "initialize":
        emit({"id": message["id"], "result": {"userAgent": "fake-app-server/1.0"}})
    elif method == "account/read":
        account = None if MODE == "logged_out" else {"type": "chatgpt", "planType": "plus", "email": None}
        emit(
            {
                "id": message["id"],
                "result": {"account": account, "requiresOpenaiAuth": True},
            }
        )
    elif method == "account/rateLimits/read":
        emit({"id": message["id"], "result": data})
    else:
        emit(
            {
                "id": message["id"],
                "error": {"code": -32601, "message": f"fake does not implement {method}"},
            }
        )
