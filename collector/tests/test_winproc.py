from __future__ import annotations

import os
import subprocess
import sys

import pytest

from codex_clock_collector import winproc


@pytest.mark.skipif(os.name != "nt", reason="Windows-only subprocess console flags")
def test_hidden_subprocess_kwargs_sets_create_no_window_and_sw_hide() -> None:
    kwargs = winproc.hidden_subprocess_kwargs()
    assert kwargs["creationflags"] == subprocess.CREATE_NO_WINDOW
    assert kwargs["startupinfo"].wShowWindow == 0
    assert kwargs["startupinfo"].dwFlags & subprocess.STARTF_USESHOWWINDOW


@pytest.mark.skipif(os.name != "nt", reason="Windows-only Win32 CreateProcessW wrapper")
def test_win32_hidden_process_pipes_stdin_stdout_and_exit_code() -> None:
    proc = winproc.Win32HiddenProcess(
        [sys.executable, "-c", "import sys; line = sys.stdin.readline().strip(); print('echo:' + line)"],
        desktop=None,
        need_stdin=True,
    )
    assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None
    proc.stdin.write("hello-utf8-你好\n")
    proc.stdin.flush()
    proc.stdin.close()
    out = proc.stdout.read().strip()
    proc.stdout.close()
    proc.stderr.close()
    assert proc.wait(timeout=10) == 0
    assert out == "echo:hello-utf8-你好"


@pytest.mark.skipif(os.name != "nt", reason="Windows-only Win32 runner")
def test_run_hidden_captures_stdout() -> None:
    result = winproc.run_hidden([sys.executable, "-c", "print('ok-hidden')"], timeout=10)
    assert result.returncode == 0
    assert result.stdout.strip() == "ok-hidden"
