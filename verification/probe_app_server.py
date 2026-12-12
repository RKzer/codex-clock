"""Phase-1 feasibility probe for the Codex app-server JSON-RPC interface.

Purpose (verification only, not the product collector):
  1. locate a Codex CLI binary on this machine,
  2. start `codex app-server` over stdio,
  3. perform the JSON-RPC handshake (initialize -> initialized),
  4. call account/rateLimits/read and dump the raw response,
  5. shut the child process down and report timing.

It never reads auth.json, never prints account identifiers, and never calls
any reset/consume endpoint. The app-server uses the machine's existing login
on its own.

Usage:
    python verification/probe_app_server.py
    python verification/probe_app_server.py --codex "C:\\path\\to\\codex.exe"
    python verification/probe_app_server.py --timeout 30 --keep-raw
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROBE_VERSION = "0.1.0"
CLIENT_NAME = "codex-clock-probe"
ARTIFACT_DIR = Path(__file__).resolve().parent / "artifacts"

# Known non-PATH locations where the Codex desktop app / plugin ships a CLI.
KNOWN_CODEX_PATHS = [
    Path.home() / ".codex" / ".sandbox-bin" / "codex.exe",
    Path.home() / ".codex" / "plugins" / ".plugin-appserver" / "codex.exe",
]


class RpcError(RuntimeError):
    """A JSON-RPC level error returned by the app-server."""

    def __init__(self, method: str, error: dict):
        self.method = method
        self.error = error
        super().__init__(f"{method} failed: {json.dumps(error, ensure_ascii=False)}")


class TimeoutError_(RuntimeError):
    pass


class NotLoggedInError(RuntimeError):
    """app-server is reachable but no ChatGPT/API account is logged in."""


def discover_codex(explicit: str | None) -> Path:
    if explicit:
        p = Path(explicit).expanduser()
        if not p.is_file():
            raise FileNotFoundError(f"--codex path does not exist: {p}")
        return p

    on_path = shutil.which("codex")
    if on_path:
        return Path(on_path)

    for p in KNOWN_CODEX_PATHS:
        if p.is_file():
            return p

    raise FileNotFoundError(
        "Codex CLI not found. Install it with: npm install -g @openai/codex"
    )


class AppServerSession:
    """Minimal stdio JSON-RPC client for `codex app-server`."""

    def __init__(self, codex: Path, request_timeout: float = 30.0, codex_home: Path | None = None,
                 label: str = "default"):
        self.codex = codex
        self.label = label
        self.request_timeout = request_timeout
        self.codex_home = codex_home
        self.proc: subprocess.Popen | None = None
        self._lines: queue.Queue[dict] = queue.Queue()
        self._seq = 0
        self._stderr_path: Path | None = None
        self._stderr_file = None

    # -- process lifecycle -------------------------------------------------
    def start(self) -> float:
        ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
        self._stderr_path = ARTIFACT_DIR / f"app_server_{self.label}_stderr.log"
        self._stderr_file = open(self._stderr_path, "w", encoding="utf-8", errors="replace")

        env = os.environ.copy()
        env.setdefault("RUST_BACKTRACE", "1")
        if self.codex_home is not None:
            env["CODEX_HOME"] = str(self.codex_home)
        creationflags = 0
        if os.name == "nt":
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        began = time.perf_counter()
        self.proc = subprocess.Popen(
            [str(self.codex), "app-server", "--listen", "stdio://"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self._stderr_file,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=env,
            creationflags=creationflags,
        )
        threading.Thread(target=self._reader, name="app-server-stdout", daemon=True).start()
        return time.perf_counter() - began

    def _reader(self) -> None:
        assert self.proc and self.proc.stdout
        for line in self.proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                self._lines.put(json.loads(line))
            except json.JSONDecodeError:
                # Non-protocol noise on stdout: keep it in the log, never crash.
                with open(ARTIFACT_DIR / f"app_server_{self.label}_stdout_noise.log", "a", encoding="utf-8") as f:
                    f.write(line + "\n")

    def _stderr_tail(self, limit: int = 1500) -> str:
        try:
            if self._stderr_path and self._stderr_path.exists():
                data = self._stderr_path.read_text(encoding="utf-8", errors="replace")
                return data[-limit:].replace("\n", " | ")
        except Exception:
            pass
        return "<unavailable>"

    def _send(self, payload: dict) -> None:
        assert self.proc and self.proc.stdin
        self.proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()

    # -- JSON-RPC ----------------------------------------------------------
    def request(self, method: str, params: dict | None = None) -> dict:
        self._seq += 1
        rid = self._seq
        msg: dict = {"id": rid, "method": method}
        if params is not None:
            msg["params"] = params
        self._send(msg)

        deadline = time.monotonic() + self.request_timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError_(f"{method}: no response within {self.request_timeout}s")
            try:
                msg = self._lines.get(timeout=min(remaining, 0.5))
            except queue.Empty:
                if self.proc and self.proc.poll() is not None:
                    raise RuntimeError(
                        f"app-server exited (code {self.proc.returncode}) before answering {method}; "
                        f"stderr tail: {self._stderr_tail()}"
                    ) from None
                continue

            if msg.get("id") == rid and ("result" in msg or "error" in msg):
                if "error" in msg:
                    raise RpcError(method, msg["error"])
                return msg.get("result") or {}

            # Server-initiated requests must be answered or the server may block.
            if "id" in msg and "method" in msg:
                self._send({
                    "id": msg["id"],
                    "error": {"code": -32601, "message": f"probe does not implement {msg['method']}"},
                })

    def notify(self, method: str, params: dict | None = None) -> None:
        msg: dict = {"method": method}
        if params is not None:
            msg["params"] = params
        self._send(msg)

    def initialize(self) -> dict:
        result = self.request(
            "initialize",
            {"clientInfo": {"name": CLIENT_NAME, "title": "Codex Clock probe", "version": PROBE_VERSION}},
        )
        self.notify("initialized")
        return result

    # -- shutdown ----------------------------------------------------------
    def close(self, grace: float = 5.0) -> dict:
        """Close stdin (documented graceful exit), then escalate."""
        info = {"graceful": False, "forced": False, "exit_code": None}
        if not self.proc:
            return info
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
        except Exception:
            pass

        try:
            self.proc.wait(timeout=grace)
            info["graceful"] = True
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            info["forced"] = True
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
        info["exit_code"] = self.proc.returncode
        if self._stderr_file:
            self._stderr_file.close()
        return info


def classify_windows(rate_limits: dict) -> dict:
    """Classify windows strictly by windowDurationMins (never by position)."""
    buckets: list[dict] = []
    snapshot = rate_limits.get("rateLimits") or {}
    by_id = rate_limits.get("rateLimitsByLimitId") or {}

    seen: set[tuple] = set()

    def add(snap: dict, limit_id: str | None) -> None:
        for slot in ("primary", "secondary"):
            win = snap.get(slot)
            if not isinstance(win, dict):
                continue
            key = (limit_id, slot, win.get("windowDurationMins"), win.get("resetsAt"))
            if key in seen:
                continue
            seen.add(key)
            buckets.append({
                "limit_id": limit_id,
                "slot": slot,
                "used_percent": win.get("usedPercent"),
                "resets_at": win.get("resetsAt"),
                "window_minutes": win.get("windowDurationMins"),
                "detail": win,
            })

    add(snapshot, snapshot.get("limitId"))
    for lid, snap in by_id.items():
        if isinstance(snap, dict):
            add(snap, lid)

    out = {"five_hour": None, "weekly": None, "other": []}
    for b in buckets:
        mins = b.get("window_minutes")
        if mins == 300 and out["five_hour"] is None:
            out["five_hour"] = b
        elif mins == 10080 and out["weekly"] is None:
            out["weekly"] = b
        else:
            out["other"].append(b)
    return out


def iso_local(ts: int | None) -> str | None:
    """Render a Unix timestamp as local ISO-8601, or None. No calculation of resets."""
    if ts is None:
        return None
    return datetime.fromtimestamp(ts, tz=timezone.utc).astimezone().isoformat()


def _magnitude_note(ts) -> str:
    if ts is None:
        return "null"
    digits = len(str(abs(int(ts))))
    if digits <= 10:
        return f"{ts} (10 digits -> unix seconds)"
    if digits <= 13:
        return f"{ts} (13 digits -> unix milliseconds)"
    return f"{ts} ({digits} digits -> unknown epoch unit)"


def sanitize_rate_limits(data: dict) -> dict:
    """Drop account-linked identifiers before persisting the raw response."""
    clean = json.loads(json.dumps(data))
    clean.pop("accountId", None)
    credits = clean.get("rateLimitResetCredits")
    if isinstance(credits, dict) and isinstance(credits.get("credits"), list):
        for credit in credits["credits"]:
            if isinstance(credit, dict):
                credit.pop("id", None)
    return clean


def redact_account(acc: dict) -> dict:
    """Summarize login state without copying identifiers or secrets."""
    account = acc.get("account") or {}
    return {
        "requires_openai_auth": acc.get("requiresOpenaiAuth"),
        "account_type": account.get("type"),
        "plan_type": account.get("planType"),
        "workspace_present": bool(account.get("workspaceName")),
        # deliberately not copied: email, chatgptAccountId, tokens
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--codex", default=None, help="path to codex executable")
    ap.add_argument("--codex-home", default=None, help="override CODEX_HOME (isolated state for negative tests)")
    ap.add_argument("--timeout", type=float, default=30.0, help="per-request timeout seconds")
    ap.add_argument("--label", default="default", help="artifact name suffix for this run")
    args = ap.parse_args()

    report: dict = {"ok": False, "stage": "discover", "errors": []}
    session = None
    try:
        codex = discover_codex(args.codex)
        report["codex_path"] = str(codex)
        report["codex_source"] = "explicit" if args.codex else ("PATH" if shutil.which("codex") else "known_location")

        version = subprocess.run(
            [str(codex), "--version"], capture_output=True, text=True, timeout=60,
            encoding="utf-8", errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout.strip()
        report["codex_version"] = version

        report["stage"] = "start"
        session = AppServerSession(codex, request_timeout=args.timeout, label=args.label,
                                   codex_home=Path(args.codex_home).expanduser() if args.codex_home else None)
        report["startup_seconds"] = round(session.start(), 3)
        if args.codex_home:
            report["codex_home"] = str(Path(args.codex_home).expanduser())

        report["stage"] = "initialize"
        t_init = time.perf_counter()
        init = session.initialize()
        report["handshake_seconds"] = round(time.perf_counter() - t_init, 3)
        report["server_user_agent"] = init.get("userAgent")
        report["initialize_ok"] = True

        report["stage"] = "account_read"
        account = session.request("account/read", {})
        report["account"] = redact_account(account)

        if report["account"].get("account_type") is None:
            raise NotLoggedInError(
                "app-server started but no account is logged in; run `codex login`"
            )

        report["stage"] = "rate_limits_read"
        t0 = time.perf_counter()
        data = session.request("account/rateLimits/read", {})
        report["read_seconds"] = round(time.perf_counter() - t0, 3)
        report["rate_limits"] = sanitize_rate_limits(data)

        report["stage"] = "parse"
        windows = classify_windows(data)
        report["windows"] = windows
        for name in ("five_hour", "weekly"):
            w = windows.get(name)
            if w:
                report[f"{name}_rendered"] = {
                    "used_percent": w["used_percent"],
                    "resets_at_raw": _magnitude_note(w["resets_at"]),
                    "resets_at_local": iso_local(w["resets_at"]),
                    "window_minutes": w["window_minutes"],
                }

        report["ok"] = True
        report["stage"] = "done"
    except RpcError as exc:
        report["errors"].append({"type": "rpc", "method": exc.method, "error": exc.error})
    except NotLoggedInError as exc:
        report["stage"] = "logged_out"
        report["errors"].append({"type": "not_logged_in", "message": str(exc)})
    except TimeoutError_ as exc:
        report["errors"].append({"type": "timeout", "message": str(exc)})
    except FileNotFoundError as exc:
        report["errors"].append({"type": "not_found", "message": str(exc)})
    except Exception as exc:  # noqa: BLE001 - probe must always produce a report
        report["errors"].append({"type": type(exc).__name__, "message": str(exc)})
    finally:
        if session:
            try:
                report["shutdown"] = session.close()
            except Exception as exc:  # noqa: BLE001
                report["errors"].append({"type": "shutdown", "message": str(exc)})

    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = ARTIFACT_DIR / f"probe_report_{args.label}.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    # Console summary (no account identifiers).
    print(f"ok={report['ok']} stage={report['stage']}")
    print(f"codex={report.get('codex_path')} version={report.get('codex_version')}")
    print(f"startup={report.get('startup_seconds')}s read={report.get('read_seconds')}s")
    if report.get("errors"):
        print("errors=" + json.dumps(report["errors"], ensure_ascii=False))
    for name in ("five_hour", "weekly"):
        rendered = report.get(f"{name}_rendered")
        if rendered:
            print(f"{name}: used={rendered['used_percent']}% window={rendered['window_minutes']}min "
                  f"resetsAt={rendered['resets_at_raw']} local={rendered['resets_at_local']}")
        else:
            print(f"{name}: NOT PRESENT")
    if report.get("windows", {}).get("other"):
        print("other windows=" + json.dumps(report["windows"]["other"], ensure_ascii=False, default=str))
    print(f"report={out_path}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
