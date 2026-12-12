"""Command line entry point for the Codex Clock collector."""

from __future__ import annotations

import argparse
import json
import logging
import logging.handlers
import os
import sys
from pathlib import Path

from .antigravity import AntigravityCollector, find_agy
from .collection import Collector
from .config import REPO_ROOT, CollectorConfig, load_config, platform_note
from .discovery import describe, find_codex, is_probably_logged_in
from .errors import CollectorError, ExitCode
from .scheduler import Scheduler
from .state import StateStore, single_instance_lock
from .uploader import BackendClient

logger = logging.getLogger("codex_clock")

AUTOSTART_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_NAME = "CodexClock"


def setup_logging(state_dir: Path, level: str) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(getattr(logging, level, logging.INFO))
    for handler in list(root.handlers):
        root.removeHandler(handler)

    console = logging.StreamHandler(stream=sys.stderr)
    console.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.addHandler(console)

    file_handler = logging.handlers.RotatingFileHandler(
        state_dir / "collector.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    root.addHandler(file_handler)


def _build(config: CollectorConfig) -> tuple[BackendClient, StateStore, Collector, AntigravityCollector]:
    assert config.server_url and config.upload_token
    backend = BackendClient(config.server_url, config.upload_token, timeout=config.http_timeout)
    state = StateStore(config.state_dir)
    collector = Collector(config, backend, state)
    agy_state = StateStore(config.state_dir, filename="antigravity_state.json")
    agy_collector = AntigravityCollector(config, backend, agy_state)
    return backend, state, collector, agy_collector


def cmd_run(config: CollectorConfig) -> int:
    backend, state, collector, agy_collector = _build(config)
    scheduler = Scheduler(
        config,
        collector,
        backend,
        state,
        extra_providers=[("antigravity", agy_collector)],
    )
    with single_instance_lock(config.state_dir):
        logger.info(
            "collector starting: server=%s state=%s (%s)",
            config.server_url,
            config.state_dir,
            platform_note(),
        )
        stop_request = config.state_dir / "stop.request"
        stop_ack = config.state_dir / "stop.ack"
        stop_ack.unlink(missing_ok=True)
        try:
            scheduler.run(lambda: stop_request.exists())
        except KeyboardInterrupt:
            logger.info("collector stopped by user")
        finally:
            stop_ack.write_text("stopped\n", encoding="utf-8")
            stop_request.unlink(missing_ok=True)
    return ExitCode.OK


def cmd_once(config: CollectorConfig) -> int:
    backend, _state, collector, _agy = _build(config)
    refresh_handled_at = None
    try:
        refresh_state = backend.read_refresh_state()
        if refresh_state.get("pending") and refresh_state.get("requested_at"):
            refresh_handled_at = refresh_state["requested_at"]
            logger.info("fulfilling remote refresh requested at %s", refresh_handled_at)
    except CollectorError as exc:
        logger.warning("could not read the refresh flag: %s", exc.message)

    with single_instance_lock(config.state_dir):
        outcome = collector.collect(refresh_handled_at=refresh_handled_at)
    summary = {
        "updated_at": outcome.payload["updated_at"],
        "windows": outcome.payload["windows"],
        "upload": outcome.upload,
        "codex_source": (outcome.payload.get("meta") or {}).get("codex_source"),
        "codex_cli_version": (outcome.payload.get("meta") or {}).get("codex_cli_version"),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return ExitCode.OK


def cmd_status(config: CollectorConfig) -> int:
    state = StateStore(config.state_dir)
    data = state.load()
    print(json.dumps(data, ensure_ascii=False, indent=2))
    return ExitCode.OK


def cmd_doctor(config: CollectorConfig) -> int:
    report: dict[str, object] = {
        "platform": platform_note(),
        "state_dir": str(config.state_dir),
        "server": config.server_url,
        "upload_token_configured": bool(config.upload_token),
        "codex_path_configured": str(config.codex_path) if config.codex_path else None,
    }
    try:
        binary = find_codex(config.codex_path)
        report.update(
            {
                "codex_found": True,
                "codex_path": str(binary.path),
                "codex_source": binary.source,
                "codex_source_label": binary.source_label,
                "codex_version": binary.version,
                "logged_in": is_probably_logged_in(binary),
            }
        )
    except CollectorError as exc:
        report.update({"codex_found": False, "codex_error": exc.as_dict()})

    try:
        agy_bin = find_agy(config.agy_path)
        report.update(
            {
                "antigravity_found": True,
                "antigravity_path": str(agy_bin.path),
                "antigravity_source": agy_bin.source,
                "antigravity_version": agy_bin.version,
            }
        )
    except CollectorError as exc:
        report.update({"antigravity_found": False, "antigravity_error": exc.as_dict()})

    if config.server_url and config.upload_token:
        backend = BackendClient(config.server_url, config.upload_token, timeout=config.http_timeout)
        try:
            report["backend_health"] = backend.health()
        except CollectorError as exc:
            report["backend_health_error"] = exc.as_dict()
    else:
        report["backend_health"] = "not configured"

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return ExitCode.OK if report.get("codex_found") else ExitCode.CLI_NOT_FOUND


def _autostart_command() -> str:
    launcher = REPO_ROOT / "collector" / "run_collector.pyw"
    if not launcher.is_file():
        raise CollectorError(f"autostart launcher missing: {launcher}")
    python = Path(sys.executable)
    pythonw = python.with_name("pythonw.exe")
    exe = pythonw if pythonw.is_file() else python
    return f'"{exe}" "{launcher}"'


def cmd_install_autostart() -> int:
    if os.name != "nt":
        raise CollectorError("autostart is only supported on Windows")
    import winreg

    command = _autostart_command()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, AUTOSTART_NAME, 0, winreg.REG_SZ, command)
    except OSError as exc:
        raise CollectorError(
            f"cannot write the autostart registry key HKCU\\{AUTOSTART_KEY}: {exc}",
            detail="run the command from a normal user session (not a restricted sandbox)",
        ) from exc
    print(f"installed HKCU\\{AUTOSTART_KEY}\\{AUTOSTART_NAME}")
    print(command)
    print("The collector will start at the next Windows sign-in.")
    return ExitCode.OK


def cmd_uninstall_autostart() -> int:
    if os.name != "nt":
        raise CollectorError("autostart is only supported on Windows")
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, AUTOSTART_KEY, 0, winreg.KEY_SET_VALUE
        ) as key:
            winreg.DeleteValue(key, AUTOSTART_NAME)
    except FileNotFoundError:
        print("autostart entry was not present")
        return ExitCode.OK
    except OSError as exc:
        raise CollectorError(
            f"cannot remove the autostart registry key HKCU\\{AUTOSTART_KEY}: {exc}",
            detail="run the command from a normal user session (not a restricted sandbox)",
        ) from exc
    print(f"removed HKCU\\{AUTOSTART_KEY}\\{AUTOSTART_NAME}")
    return ExitCode.OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="codex_clock_collector",
        description="Codex Clock Windows collector (app-server -> backend).",
    )
    parser.add_argument("--state-dir", help="override CODEX_CLOCK_STATE_DIR")
    parser.add_argument("--log-level", help="override CODEX_CLOCK_LOG_LEVEL")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("run", help="run the scheduler until interrupted")
    sub.add_parser("once", help="collect and upload once, then exit")
    sub.add_parser("status", help="print the local state file")
    sub.add_parser("doctor", help="diagnose CLI discovery, login and backend health")
    sub.add_parser("install-autostart", help="register the collector at Windows sign-in")
    sub.add_parser("uninstall-autostart", help="remove the sign-in entry")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.state_dir:
        os.environ["CODEX_CLOCK_STATE_DIR"] = args.state_dir
    if args.log_level:
        os.environ["CODEX_CLOCK_LOG_LEVEL"] = args.log_level

    try:
        if args.command in ("status", "install-autostart", "uninstall-autostart"):
            config = load_config(require_server=False, require_token=False)
        elif args.command == "doctor":
            config = load_config(require_server=False, require_token=False)
        else:
            config = load_config(require_server=True, require_token=True)

        setup_logging(config.state_dir, config.log_level)
        if args.command == "run":
            return cmd_run(config)
        if args.command == "once":
            return cmd_once(config)
        if args.command == "status":
            return cmd_status(config)
        if args.command == "doctor":
            return cmd_doctor(config)
        if args.command == "install-autostart":
            return cmd_install_autostart()
        if args.command == "uninstall-autostart":
            return cmd_uninstall_autostart()
        raise CollectorError(f"unknown command: {args.command}")
    except CollectorError as exc:
        print(f"ERROR [{exc.kind}] {exc.message}", file=sys.stderr)
        if exc.detail:
            print(f"detail: {exc.detail}", file=sys.stderr)
        return exc.exit_code
    except KeyboardInterrupt:
        return ExitCode.OK


if __name__ == "__main__":
    sys.exit(main())
