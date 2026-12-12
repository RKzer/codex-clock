# Codex Clock — Windows desktop

This folder contains the v1.0 Windows desktop prototype. It is **not a second
backend**: the window loads the existing FastAPI/PWA at
`http://127.0.0.1:8787/?desktop=1`, and the phone continues to use Caddy at
`https://<LAN-IP>:8443/`.

## Stack

- Python 3.14 (same `.venv` as the backend)
- pywebview 6.2.1 with the Edge WebView2 backend
- pystray 0.19.5 tray/menu + Pillow; native `Shell_NotifyIcon` implementation retained as fallback/reference
- Windows Desktop Runtime 8/9/10 (required by Python.NET/coreclr)
- No Electron, no second database, no second collector

## Files

| File | Purpose |
| --- | --- |
| `app.py` | Window, JS bridge, close-to-tray logic, token injection |
| `lifecycle.py` | Start/stop only the desktop-owned service PIDs |
| `settings.py` | `%APPDATA%\CodexClock\desktop-settings.json` |
| `single_instance.py` | Windows named mutex |
| `tray.py` | pystray tray/menu facade |
| `native_tray.py` | Native Win32 notification-area icon + menu |
| `pywebview_compat.py` | Tiny pywebview 6.2.1 coreclr WinForms compatibility shim |
| `runtimeconfig.json` | .NET WindowsDesktop runtime selection |
| `requirements.txt` | Desktop-only Python packages |

## Run

If the project/venv carries a Low Integrity label (common when the folder was
created by a restricted agent/sandbox), `scripts/start_desktop.ps1` detects
`S-1-16-4096` and runs the desktop/backend/collector with the medium-integrity
system Python, adding `.venv\Lib\site-packages` through `PYTHONPATH`. This is
required because Windows blocks tray registration and `~/.codex` writes from
Low Integrity processes.


```powershell
powershell -ExecutionPolicy Bypass -File scripts\start_desktop.ps1
# or double-click Start Codex Clock.cmd
```

The app starts/reuses FastAPI, Caddy and Collector through
`start_lan_stack.ps1 -StateFile .runtime\desktop-stack.json`.

- External services that were already running are not claimed.
- The stop script only stops PIDs recorded in `desktop-stack.json`, and checks
  the process command line before killing each PID.
- `Stop Codex Clock.cmd` writes `.runtime/desktop.quit`; a monitor thread asks the
  desktop to exit gracefully and waits for its lifecycle cleanup.
- A second launch writes `.runtime/desktop.show` and exits; the existing window
  is restored (single-instance behavior).

## Desktop-only settings

The settings page has an extra card, only rendered when the URL is loaded by
the desktop shell (`?desktop=1`) and `window.pywebview.api` exists:

- close window → hide to tray (default)
- close window → quit the application

The value is stored in the Windows user profile, never in SQLite, and never
shown on the phone PWA.

## Why the compatibility shim

pywebview 6.2.1 imports a Vista folder-picker helper from WinForms at module
import time. Under Python.NET 3.2/coreclr, `IFileDialog` COM types are not
exposed and that class fails. The shim replaces only `OpenFolderDialog` (not used
by this prototype) before pywebview imports WinForms. The .NET runtime is
selected explicitly with `PYTHONNET_RUNTIME=coreclr` and a WindowsDesktop
runtimeconfig, because the default netfx loader cannot resolve
`Python.Runtime.Loader.Initialize` for the netstandard assembly.

## Tests

```powershell
$env:PYTHONPATH=".;backend;collector"
.venv\Scripts\python.exe -m pytest desktop\tests -q
```

The tests cover settings round-trip/corruption, named mutex, tray callbacks,
close-to-tray vs close-to-quit decisions, and tray status classification.
Actual window screenshots and manual checks are in
[`docs/d1-desktop-report.md`](../docs/d1-desktop-report.md).
