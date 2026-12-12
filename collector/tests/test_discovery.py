from __future__ import annotations

from pathlib import Path

import pytest

from codex_clock_collector import discovery
from codex_clock_collector.errors import CodexNotFound


def make_file(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")
    return path


def test_missing_configured_path_never_falls_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    on_path = make_file(tmp_path / "path" / "codex.exe")
    monkeypatch.setattr(discovery.shutil, "which", lambda name: str(on_path))
    with pytest.raises(CodexNotFound) as excinfo:
        discovery.find_codex(tmp_path / "missing" / "codex.exe")
    assert "does not point to a file" in excinfo.value.message
    assert "npm install -g @openai/codex" in (excinfo.value.detail or "")


def test_config_path_has_priority(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    configured = make_file(tmp_path / "custom" / "codex.exe")
    on_path = make_file(tmp_path / "path" / "codex.exe")
    monkeypatch.setattr(discovery.shutil, "which", lambda name: str(on_path))
    monkeypatch.setattr(discovery, "_read_version", lambda path: "codex-cli test")
    binary = discovery.find_codex(configured)
    assert binary.path == configured.resolve()
    assert binary.source == "config"
    assert binary.version == "codex-cli test"


def test_path_is_second_priority(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    on_path = make_file(tmp_path / "path" / "codex.exe")
    monkeypatch.setattr(discovery.shutil, "which", lambda name: str(on_path))
    monkeypatch.setattr(discovery, "_read_version", lambda path: None)
    binary = discovery.find_codex(None)
    assert binary.path == on_path.resolve()
    assert binary.source == "path"


def test_desktop_bundle_is_last_resort(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bundled = make_file(tmp_path / ".codex" / ".sandbox-bin" / "codex.exe")
    monkeypatch.setattr(discovery.shutil, "which", lambda name: None)
    monkeypatch.setattr(discovery, "_find_windows_store_codex", lambda: None)
    monkeypatch.setattr(discovery.Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setattr(discovery, "_read_version", lambda path: "codex-cli 0.166.0-alpha.5.1")
    binary = discovery.find_codex(None)
    assert binary.path == bundled
    assert binary.source == "desktop_bundle"
    assert "非公开" in binary.source_label


def test_windows_store_beats_desktop_bundle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store_exe = make_file(tmp_path / "WindowsApps" / "OpenAI.Codex_26.1209.2770.0_x64__2p2nqsd0c76g0" / "app" / "resources" / "codex.exe")
    make_file(tmp_path / ".codex" / ".sandbox-bin" / "codex.exe")
    monkeypatch.setattr(discovery.shutil, "which", lambda name: None)
    monkeypatch.setattr(discovery, "_find_windows_store_codex", lambda: store_exe)
    monkeypatch.setattr(discovery.Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setattr(discovery, "_read_version", lambda path: "codex-cli 0.177.1")
    binary = discovery.find_codex(None)
    assert binary.path == store_exe
    assert binary.source == "windows_store"
    assert "Microsoft Store" in binary.source_label


def test_no_cli_reports_install_hint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(discovery.shutil, "which", lambda name: None)
    monkeypatch.setattr(discovery, "_find_windows_store_codex", lambda: None)
    monkeypatch.setattr(discovery.Path, "home", classmethod(lambda cls: tmp_path))
    with pytest.raises(CodexNotFound) as excinfo:
        discovery.find_codex(None)
    assert "not found" in excinfo.value.message
    assert "npm install -g @openai/codex" in (excinfo.value.detail or "")


def test_cmd_shim_is_wrapped_with_cmd_exe(tmp_path: Path) -> None:
    shim = make_file(tmp_path / "codex.cmd")
    binary = discovery.CodexBinary(path=shim, source="path", version=None)
    assert binary.command[:3] == ["cmd.exe", "/d", "/c"]
    assert binary.command[3] == str(shim)
    assert binary.app_server_command[-3:] == ["app-server", "--listen", "stdio://"]
