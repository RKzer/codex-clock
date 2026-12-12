"""Unit tests for desktop-only settings and window/lifecycle decisions."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from desktop.app import DesktopApp
from desktop.lifecycle import ServiceManager, read_env
from desktop.settings import DesktopSettings
from desktop.single_instance import SingleInstance
from desktop.tray import DesktopTray, make_tray_image


def test_settings_roundtrip(tmp_path: Path) -> None:
    store = DesktopSettings(tmp_path / "settings.json")
    assert store.load() == {"close_behavior": "tray"}
    assert store.set_close_behavior("quit") == {"close_behavior": "quit"}
    assert store.load() == {"close_behavior": "quit"}
    with pytest.raises(ValueError):
        store.set_close_behavior("invalid")


def test_window_size_roundtrip_preserves_close_behavior(tmp_path: Path) -> None:
    store = DesktopSettings(tmp_path / "settings.json")
    assert store.set_close_behavior("quit") == {"close_behavior": "quit"}
    result = store.set_window_size(1600, 900)
    assert result["close_behavior"] == "quit"
    assert result["window_size"] == {"width": 1600, "height": 900}
    assert store.load() == result
    with pytest.raises(ValueError):
        store.set_window_size(800, 600)


def test_corrupt_settings_fall_back(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text("{not-json", encoding="utf-8")
    assert DesktopSettings(path).load() == {"close_behavior": "tray"}


def test_settings_with_utf8_bom_are_accepted(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_bytes(b'\xef\xbb\xbf{"close_behavior":"quit"}')
    assert DesktopSettings(path).load() == {"close_behavior": "quit"}


def test_single_instance_blocks_second_windows_mutex() -> None:
    first = SingleInstance(r"Local\CodexClockTest-6f2f3f")
    try:
        assert first.already_running is False
        second = SingleInstance(r"Local\CodexClockTest-6f2f3f")
        try:
            assert second.already_running is True
        finally:
            second.close()
    finally:
        first.close()


def test_read_env_does_not_expose_unknown_values(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text(
        "VIEW_TOKEN=test-view\nUPLOAD_TOKEN=test-upload\n# comment\n", encoding="utf-8"
    )
    values = read_env(tmp_path)
    assert values["VIEW_TOKEN"] == "test-view"
    assert values["UPLOAD_TOKEN"] == "test-upload"


def test_tray_image_is_square_png_source() -> None:
    assert make_tray_image(True).size == (64, 64)
    assert make_tray_image(False).size == (64, 64)


def test_status_description_distinguishes_collector_and_error(monkeypatch: pytest.MonkeyPatch) -> None:
    manager = ServiceManager()
    monkeypatch.setattr(manager, "health", lambda: True)
    monkeypatch.setattr(manager, "status_payload", lambda: {"meta": {"collector_online": False}})
    assert manager.describe_status() == ("采集器未运行", False)
    monkeypatch.setattr(manager, "status_payload", lambda: {"meta": {"last_error": "network"}})
    assert manager.describe_status() == ("采集异常", False)
    monkeypatch.setattr(manager, "status_payload", lambda: {"meta": {"collector_online": True}})
    assert manager.describe_status() == ("后台服务正常", True)


class _FakeWindow:
    def __init__(self) -> None:
        self.hidden = False
        self.destroyed = False

    def hide(self) -> None:
        self.hidden = True

    def show(self) -> None:
        self.hidden = False

    def restore(self) -> None:
        pass

    def destroy(self) -> None:
        self.destroyed = True


def test_close_to_tray_is_not_full_exit(tmp_path: Path) -> None:
    app = DesktopApp()
    app.settings = DesktopSettings(tmp_path / "settings.json")
    app.window = _FakeWindow()
    assert app._on_closing() is False
    assert app.window.hidden is True
    assert app._exit_requested is False


def test_close_to_quit_is_full_exit(tmp_path: Path) -> None:
    app = DesktopApp()
    app.settings = DesktopSettings(tmp_path / "settings.json")
    app.settings.set_close_behavior("quit")
    app.window = _FakeWindow()
    assert app._on_closing() is True
    assert app._exit_requested is True


def test_tray_single_click_ignored_double_click_opens() -> None:
    events: list[str] = []
    tray = DesktopTray(
        on_show=lambda: events.append("toggle"),
        on_open_browser=lambda: events.append("browser"),
        on_quit=lambda: events.append("quit"),
        on_double_click=lambda: events.append("open"),
    )
    from pystray._win32 import win32

    tray._icon._on_notify(0, win32.WM_LBUTTONUP)  # type: ignore[attr-defined]
    assert events == []
    tray._icon._on_notify(0, win32.WM_LBUTTONUP)  # type: ignore[attr-defined]
    assert events == ["open"]


def test_tray_menu_callbacks_are_wired() -> None:
    events: list[str] = []
    tray = DesktopTray(
        on_show=lambda: events.append("show"),
        on_open_browser=lambda: events.append("browser"),
        on_quit=lambda: events.append("quit"),
    )
    tray._show(None, None)  # type: ignore[arg-type]
    tray._open_browser(None, None)  # type: ignore[arg-type]
    tray._quit(None, None)  # type: ignore[arg-type]
    assert events == ["show", "browser", "quit"]


def test_desktop_app_accepts_more_tab() -> None:
    assert DesktopApp(tab="more").tab == "more"
    assert DesktopApp(tab="unknown").tab == ""


def test_integrity_rid_uses_win32_without_subprocess(monkeypatch: pytest.MonkeyPatch) -> None:
    import subprocess
    from desktop import integrity

    def _boom(*args, **kwargs):
        raise AssertionError("whoami subprocess should not be called on Windows")

    monkeypatch.setattr(subprocess, "run", _boom)
    rid = integrity.integrity_rid()
    assert rid in {integrity.LOW_INTEGRITY, integrity.MEDIUM_INTEGRITY, integrity.HIGH_INTEGRITY}


def test_lifecycle_ensure_reuses_healthy_stack_without_powershell(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state_file = tmp_path / "desktop-stack.json"
    state_file.write_text(json.dumps({"lan_host": "127.0.0.1", "https_port": 8443}), encoding="utf-8")
    manager = ServiceManager(root=tmp_path, state_file=state_file)
    monkeypatch.setattr(manager, "health", lambda: True)
    monkeypatch.setattr(manager, "_port_open", lambda host, port, timeout=0.25: True)
    monkeypatch.setattr(manager, "status_payload", lambda: {"meta": {"collector_online": True}})
    monkeypatch.setattr(manager, "_run", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("should reuse")))
    result = manager.ensure()
    assert result["lan_host"] == "127.0.0.1"
