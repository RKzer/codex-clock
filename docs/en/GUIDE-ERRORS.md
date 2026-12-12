# Codex Clock Troubleshooting & Error Reference

> Quick reference for Collector exit codes, HTTP status codes, and common Windows / mobile issues.

---

## 1. Collector Error Kinds & Exit Codes

Visible in UI hints, `.runtime/collector-state/collector.log`, or `python -m codex_clock_collector doctor`:

| ExitCode | `kind` | Meaning | Resolution |
| --- | --- | --- | --- |
| `0` | — | Success | None needed |
| `1` | `internal` | Unexpected exception | Inspect `.runtime/collector-state/collector.log` |
| `2` | `config` | Missing/invalid `.env` setting | Verify `CODEX_CLOCK_SERVER`, `UPLOAD_TOKEN`, `STALE_AFTER_SECONDS` |
| `3` | `codex_not_found` | Codex CLI not found or stale explicit path | If `CODEX_CLOCK_CODEX_PATH` points to an older `WindowsApps\OpenAI.Codex_*` folder after a Store update, comment it out in `.env` so auto-discovery tracks the newest version |
| `3` | `agy_not_found` | Antigravity CLI (`agy`) not found | Install via `irm https://antigravity.google/cli/install.ps1 | iex` or set `CODEX_CLOCK_AGY_PATH` |
| `4` | `app_server` | `codex app-server` or `agy usage` failed / timed out | Check PC proxy/network and CLI standalone execution; raise `CODEX_CLOCK_APP_SERVER_TIMEOUT` if needed |
| `5` | `not_logged_in` | CLI reachable but unauthenticated | Run `codex login` or `agy login` in a terminal |
| `6` | `rate_limit_parse` | Unexpected upstream payload shape | Check raw output via `agy usage --output-format json` or `verification/probe_app_server.py` |
| `6` | `time_unit` | Unexpected `resetsAt` timestamp unit | Check CLI update changes against `ratelimits.py` |
| `7` | `upload` | Failed posting snapshot to `127.0.0.1:8787` | Ensure backend FastAPI is running and `UPLOAD_TOKEN` matches `.env` |
| `8` | `locked` | Another Collector already holds `collector.lock` | Run `Stop Codex Clock.cmd` before starting a new instance |

---

## 2. HTTP Status Codes

| Code | Context | Resolution |
| --- | --- | --- |
| `401` | `/api/v1/status`, `/providers`, etc. | Check `VIEW_TOKEN` on phone or `UPLOAD_TOKEN` in `.env` |
| `404` | `/api/v1/providers/{id}/status` | Unknown provider ID (currently `antigravity`, `deepseek`) |
| `422` | `POST /api/v1/status` | Snapshot missing both `five_hour` and `weekly` windows or timezone-naive timestamp |
| `502` / `503` | `https://<LAN-IP>:8443/api/v1/...` | Caddy is running but local FastAPI (`127.0.0.1:8787`) is stopped; check `.runtime/backend.err.log` |

---

## 3. Windows Desktop Issues

- **`WinError 10013` binding port `8787`**: Windows NAT (`winnat`) or Hyper-V/WSL reserved a port range covering `8787`. Check `netsh interface ipv4 show excludedportrange protocol=tcp` and run `Restart-Service winnat` in Administrator PowerShell (or change the port).
- **Low-integrity session / tray icon missing**: Always launch from Explorer (Desktop/Start Menu shortcut or `Start Codex Clock.vbs`), not from a restricted low-integrity sandbox terminal.
- **UI not reflecting an update**: Right-click tray → **Exit Codex Clock** (or run `Stop Codex Clock.cmd`), then re-open from the Desktop shortcut.

---

## 4. Mobile PWA Issues

| Symptom | Check First | Fix |
| --- | --- | --- |
| `Failed to fetch` / cannot reach PC | Visit `https://<LAN-IP>:8443/api/v1/health` on phone | Turn off phone VPN (or bypass LAN), verify same Wi-Fi, check router AP isolation, and update firewall rule if phone IP changed (`scripts\firewall_lan.ps1 -PhoneIP <new-ip>`) |
| Certificate warning on phone | Android Trusted CA credentials | Re-import `certs\CodexClock-LAN-RootCA.crt` (or download `/ca.crt`) as a **CA certificate** |
| "PC collector is not running" | `.runtime/collector-state/collector.log` | Restart via Desktop icon or `Start Codex Clock.vbs` |
| DeepSeek balance error | `.runtime/backend.err.log` | Verify `DEEPSEEK_BALANCE_API_KEY` in `.env` and outbound access to `https://api.deepseek.com/user/balance` |
