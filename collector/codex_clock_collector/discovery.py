"""Locate the Codex CLI in the priority order required by the supplement."""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .errors import CodexNotFound
from .winproc import run_hidden

_VERSION_CACHE: dict[tuple[str, int], str | None] = {}

INSTALL_HINT = (
    "Install the official Codex CLI with `npm install -g @openai/codex` "
    "and run `codex login`, then retry. Alternatively set "
    "CODEX_CLOCK_CODEX_PATH to the codex executable."
)

SOURCE_LABELS = {
    "config": "配置文件 CODEX_CLOCK_CODEX_PATH",
    "path": "PATH 中的 codex",
    "windows_store": "Codex Microsoft Store 桌面端",
    "desktop_bundle": "Codex 桌面端捆绑 CLI（非公开稳定接口）",
}


@dataclass(frozen=True)
class CodexBinary:
    path: Path
    source: str
    version: str | None

    @property
    def command(self) -> list[str]:
        """Command prefix able to execute the binary (handles npm .cmd shims)."""
        if self.path.suffix.lower() in {".cmd", ".bat"}:
            return ["cmd.exe", "/d", "/c", str(self.path)]
        return [str(self.path)]

    @property
    def app_server_command(self) -> list[str]:
        """The exact phase-1 verified invocation."""
        return self.command + ["app-server", "--listen", "stdio://"]

    @property
    def source_label(self) -> str:
        return SOURCE_LABELS.get(self.source, self.source)


def _read_version(path: Path) -> str | None:
    cache_key: tuple[str, int] | None = None
    try:
        cache_key = (str(path.resolve()), path.stat().st_mtime_ns)
        if cache_key in _VERSION_CACHE:
            return _VERSION_CACHE[cache_key]
    except OSError:
        cache_key = None

    command = [str(path)]
    if path.suffix.lower() in {".cmd", ".bat"}:
        command = ["cmd.exe", "/d", "/c", str(path)]
    try:
        result = run_hidden(command + ["--version"], timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None

    version: str | None = None
    for line in (result.stdout or "").splitlines():
        line = line.strip()
        if line.lower().startswith("codex-cli ") or line.lower().startswith("codex "):
            version = line
            break
    if version is None:
        lines = [line.strip() for line in (result.stdout or "").splitlines() if line.strip()]
        version = lines[-1] if lines else None
    if cache_key is not None:
        _VERSION_CACHE[cache_key] = version
    return version


def _parse_store_version(package_name: str) -> tuple[int, ...]:
    parts = package_name.split("_")
    if len(parts) < 2:
        return ()
    nums: list[int] = []
    for piece in parts[1].split("."):
        try:
            nums.append(int(piece))
        except ValueError:
            return ()
    return tuple(nums)


def _find_windows_store_codex() -> Path | None:
    """Discover the newest Microsoft Store `OpenAI.Codex_*` app-bundled CLI."""
    if os.name != "nt":
        return None
    try:
        import winreg

        packages_key = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\Repository\Packages"
        candidates: list[tuple[tuple[int, ...], Path]] = []
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, packages_key) as root_key:
            index = 0
            while True:
                try:
                    sub_name = winreg.EnumKey(root_key, index)
                except OSError:
                    break
                index += 1
                if not sub_name.startswith("OpenAI.Codex_"):
                    continue
                try:
                    with winreg.OpenKey(root_key, sub_name) as pkg_key:
                        root_dir, _ = winreg.QueryValueEx(pkg_key, "PackageRootFolder")
                except OSError:
                    continue
                exe = Path(str(root_dir)) / "app" / "resources" / "codex.exe"
                try:
                    if exe.is_file():
                        candidates.append((_parse_store_version(sub_name), exe))
                except OSError:
                    continue
        if candidates:
            candidates.sort(key=lambda item: item[0], reverse=True)
            return candidates[0][1]
    except OSError:
        return None
    return None


def find_codex(config_path: Path | None = None) -> CodexBinary:
    """Resolve the CLI. An explicitly configured path never falls back silently."""
    if config_path is not None:
        path = config_path.expanduser()
        if not path.is_file():
            raise CodexNotFound(
                f"CODEX_CLOCK_CODEX_PATH does not point to a file: {path}",
                detail=INSTALL_HINT,
            )
        return CodexBinary(path=path.resolve(), source="config", version=_read_version(path))

    on_path = shutil.which("codex")
    if on_path:
        path = Path(on_path)
        return CodexBinary(path=path.resolve(), source="path", version=_read_version(path))

    store_cli = _find_windows_store_codex()
    if store_cli is not None:
        return CodexBinary(path=store_cli, source="windows_store", version=_read_version(store_cli))

    bundled = Path.home() / ".codex" / ".sandbox-bin" / "codex.exe"
    if bundled.is_file():
        return CodexBinary(path=bundled, source="desktop_bundle", version=_read_version(bundled))

    raise CodexNotFound(
        "Codex CLI not found (checked CODEX_CLOCK_CODEX_PATH, PATH, Microsoft Store app and the desktop bundle).",
        detail=INSTALL_HINT,
    )


def describe(binary: CodexBinary) -> str:
    return f"{binary.path} | source={binary.source_label} | version={binary.version or 'unknown'}"


def is_probably_logged_in(binary: CodexBinary) -> bool | None:
    """Best-effort, credential-free login status via the official CLI."""
    command = binary.command + ["login", "status"]
    try:
        result = run_hidden(command, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return False
    return "logged in" in (result.stdout or "").lower()


if os.name != "nt":  # pragma: no cover - documented behaviour only
    # The desktop bundle path is Windows-specific; discovery still works via PATH.
    pass
