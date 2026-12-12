<div align="center">

# 🕐 Codex Clock

**A personal, local-first multi-AI quota watcher for Windows — built by RKzer**

`Windows 10 / 11` · `v1.0.0` · `Personal Project` · `MIT License`

[简体中文](README.md) | **English**

</div>

---

No cloud server and no always-on Docker required: all credentials and quota collection stay strictly on your Windows PC, combining a **Windows desktop app (with system tray)**, a **LAN web UI**, and an **offline-capable mobile PWA** so you can glance at your remaining quota and reset countdown right from your phone.

---

## Preview

<table>
  <tr>
    <td width="68%" align="center">
      <img src="docs/assets/preview-desktop.png" alt="Windows Desktop - Local Quota" />
      <br /><sub>Windows Desktop · Local Codex Quota</sub>
    </td>
    <td width="32%" align="center">
      <img src="docs/assets/preview-mobile.png" alt="Mobile PWA - Local Quota" />
      <br /><sub>Offline Mobile PWA · Local Quota</sub>
    </td>
  </tr>
  <tr>
    <td colspan="2" align="center">
      <img src="docs/assets/preview-more-ai.png" alt="More AI Switcher - Antigravity & DeepSeek" width="82%" />
      <br /><sub>More AI · Switch between Antigravity and DeepSeek</sub>
    </td>
  </tr>
</table>

---

## Background

Both Codex and Antigravity have CLI commands that return quota status, but checking them manually is tedious—and once you step away from your monitor, there's no quick way to glance at how much quota is left or when it resets.

This project started purely for convenience: I didn't want to open Codex and click through menus just to check my usage, nor be tied to my PC screen. When taking a break, my phone is always within reach—so I built Codex Clock to collect quotas and reset timers locally on Windows, serve them over LAN HTTPS to my phone, and pin a PWA icon on the home screen for instant one-tap checks.

Due to limited hardware on hand, real-device testing so far has only covered **Windows 11** and an **Android (iQOO)** phone, and some features are still minimal. Hope it serves as a simple, useful reference for anyone with the same need.

---

## Highlights

- **Unified Multi-Device Experience**
  - **Windows Desktop App**: `pywebview` + Edge WebView2 + `pystray` system tray; supports proportional window scaling, close-to-tray (keeping background services running for your phone), and one-click full exit.
  - **Offline Mobile PWA**: Shares the exact same web shell; Service Worker (Cache First) + `localStorage` allow **offline cold starts** on your phone even when the PC is powered off, keeping countdowns ticking from the last snapshot.
  - **LAN Web UI**: Portable Caddy serves LAN HTTPS (`<LAN-IP>:8443`), while FastAPI listens strictly on `127.0.0.1:8787`.
- **Multi-AI Quota & Balance Tracking**
  - **Local (Codex)**: Collects 5-hour and weekly quota, remaining percentage, and true reset countdown via the official read-only `codex app-server` interface; automatically discovers the newest Microsoft Store `OpenAI.Codex`, `PATH`, or bundled CLI.
  - **More AI (Top-Right Icon Switcher)**:
    - **Antigravity**: Automatically collects 5-hour and weekly quotas via the official `agy` CLI (`agy usage --output-format json`).
    - **DeepSeek**: Optional backend-only balance lookup (`GET https://api.deepseek.com/user/balance`, 5-min cache) when `DEEPSEEK_BALANCE_API_KEY` is set in `.env`; shows a clean placeholder view otherwise.
- **Languages, Alerts & Desktop Preferences**
  - **4-Language Switcher**: Built-in custom dropdown in Settings switching instantly between **简体中文 (default)**, **繁體中文**, **English**, and **日本語** (saved per device).
  - **Quota Reset Alerts**: Off by default; configure per-window lead-time alerts for 5-hour and weekly quotas, plus an optional mobile persistent countdown notification.
  - **Desktop Controls**: Standalone Window Size card with proportional scaling and Close-to-Tray vs. Full-Exit preference.

---

## Architecture

> For data flow, state machine, and SQLite schema details, see [Architecture](docs/en/ARCHITECTURE.md).

```text
Codex CLI / Store App   ──┐
Antigravity CLI (agy)   ──┼─► Collector (Windows Python)
                          │        │  POST (UPLOAD_TOKEN)
                          │        ▼
DeepSeek /user/balance  ──┼─► FastAPI + SQLite (127.0.0.1:8787)
                          │        ▲  GET / POST refresh (VIEW_TOKEN)
                          │        ├── Windows Desktop App (pywebview + tray)
                          │        └── Caddy (<LAN-IP>:8443, TLS)
                          │                 ▲
                          │                 └── Mobile PWA (Service Worker offline shell)
```

---

## Quick Start (Windows One-Click Setup)

> For full step-by-step instructions, see [Deployment Guide](docs/en/GUIDE-DEPLOYMENT.md) · [LAN HTTPS & Certificates](docs/en/LAN-HTTPS.md).

### Prerequisites

- Windows 10 / 11 (tested on Windows 11)
- **Python 3.11+** (check `Add python.exe to PATH` during installation)
- **Microsoft Edge WebView2 Runtime** & **.NET Desktop Runtime 8+** (required for the desktop window)
- Installed and signed-in **Codex** (Microsoft Store app or `codex` CLI); optionally install the official `agy` CLI for Antigravity

### One-Click Setup

1. Download and extract this repository (or `git clone`).
2. Double-click **`Setup Codex Clock.cmd`** in the repository root (or run `powershell -ExecutionPolicy Bypass -File scripts\setup_wizard.ps1`).
3. The wizard automatically:
   - Unblocks downloaded files (`Unblock-File`) to clear Windows Mark-of-the-Web security warnings;
   - Checks prerequisites, creates `.venv`, and installs dependencies;
   - Generates strong random `UPLOAD_TOKEN` and `VIEW_TOKEN` in `.env`;
   - Downloads portable Caddy and starts the local stack;
   - Trusts the LAN root CA for the current Windows user and exports the public certificate `certs\CodexClock-LAN-RootCA.crt`;
   - Adds a scoped Windows Firewall rule allowing only your phone's LAN IP to TCP `8443` (never disables the firewall);
   - Installs **Desktop & Start Menu shortcuts** with the Clock icon (silent launch, no console flash).

---

## Daily Usage (VPN / Proxy & Background App Requirements)

> For full usage instructions, language switching, and phone PWA setup, see [Usage Guide](docs/en/GUIDE-USAGE.md). For error codes and fixes, see [Troubleshooting](docs/en/GUIDE-ERRORS.md).

### 1. Proxy / VPN & Background Client Requirements

| Component / Device | VPN / Proxy Needed? | Must Stay Open? | Details |
| --- | --- | --- | --- |
| **Windows PC** | **Yes** (if OpenAI / Google require a proxy in your region) | Only **Codex Clock** | All upstream quota queries originate from the Windows PC. |
| **Phone (PWA / Browser)** | **No** | No | Your phone only connects to your PC over LAN (`https://<PC-LAN-IP>:8443`). **If your phone runs a global VPN, turn it off or bypass LAN subnets**, otherwise LAN connections may fail. |
| **Codex Desktop / CLI** | Uses PC proxy | **No (even after reboot)** | Login state is persisted locally by Codex. **After rebooting your PC, just start your proxy + Codex Clock**—no need to open Codex (only sign in again if the session expires or you log out). |
| **Antigravity Desktop / CLI** | Uses PC proxy | **No (even after reboot)** | OAuth state is persisted locally by the official `agy` CLI. **After rebooting your PC, just start your proxy + Codex Clock**—no need to open Antigravity (only re-run `agy login` if the session expires). |
| **DeepSeek (Optional)** | **No** | **No** | Queried directly from the PC backend (`GET /user/balance`) only if `DEEPSEEK_BALANCE_API_KEY` is configured in `.env`. |

### 2. Launch, Tray Residency & Shutdown

1. Ensure your **PC** can reach OpenAI / Google (proxy on PC if needed; **no VPN needed on your phone**, just the same Wi-Fi).
2. Double-click the Desktop **Codex Clock** shortcut (or search `Codex Clock` in Start Menu / run `Start Codex Clock.vbs`).
3. **Background Residency**: Closing the desktop window (`×`) minimizes it to the **system tray** by default. FastAPI, Caddy, and Collector stay running so your phone can check or sync anytime.
4. **Phone Pairing** (one-time setup; see [LAN HTTPS & Certificates](docs/en/LAN-HTTPS.md)):
   - Open `https://<PC-LAN-IP>:8443/ca.crt` on your phone to download and trust the public root CA (or copy `certs\CodexClock-LAN-RootCA.crt` via USB);
   - Open `https://<PC-LAN-IP>:8443/`, enter `VIEW_TOKEN` from `.env`, and choose **Add to Home Screen / Install App**.
5. **Full Exit**: Right-click the tray clock icon → **Exit Codex Clock**, or double-click `Stop Codex Clock.cmd`. Even after exiting, the mobile PWA still cold-starts offline from cached data.

---

## Optional Configuration (`.env`)

Copy `.env.example` to `.env` (auto-generated by `Setup Codex Clock.cmd`):

| Variable | Description |
| --- | --- |
| `UPLOAD_TOKEN` / `VIEW_TOKEN` | Separate collector upload token and read-only view token (≥16 chars, must differ) |
| `CODEX_CLOCK_CODEX_PATH` | Optional; leave blank to auto-detect `PATH` → newest Microsoft Store `OpenAI.Codex` → bundled CLI |
| `CODEX_CLOCK_AGY_PATH` | Optional; leave blank to auto-detect `PATH` and `%LOCALAPPDATA%\agy\bin\agy.exe` |
| `DEEPSEEK_BALANCE_API_KEY` | Optional, backend-only key for DeepSeek balance; leave blank for placeholder mode |
| `STALE_AFTER_SECONDS` | Age threshold in seconds before marking a snapshot stale (default `900`) |

---

## Security Boundaries

- **Never reads or uploads Codex / Antigravity credential files**—only invokes official read-only CLI queries.
- **Strict token separation**: `UPLOAD_TOKEN` stays on the PC collector; phones only receive read-only `VIEW_TOKEN`.
- **DeepSeek API Key stays backend-only**: never stored in SQLite, logs, PWA responses, or `localStorage`.
- **FastAPI binds strictly to `127.0.0.1:8787`**; LAN access goes solely through Caddy HTTPS with a single-phone-IP firewall rule.
- **Service Worker never caches `/api/` responses**; `/ca.crt` serves only the public root certificate and rejects any file containing private key markers.

---

## Running Tests

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_tests.ps1
```

---

## Documentation

| Guide | Description | 中文版 |
| --- | --- | --- |
| [Deployment Guide](docs/en/GUIDE-DEPLOYMENT.md) | One-click setup, prerequisites, and phone pairing | [部署流程教程](docs/GUIDE-DEPLOYMENT.md) |
| [Usage Guide](docs/en/GUIDE-USAGE.md) | Proxy/background rules, pages, language switcher & offline PWA | [日常使用流程](docs/GUIDE-USAGE.md) |
| [Troubleshooting](docs/en/GUIDE-ERRORS.md) | Collector exit codes, HTTP errors & common fixes | [错误码与故障排查文档](docs/GUIDE-ERRORS.md) |
| [LAN HTTPS & Certificates](docs/en/LAN-HTTPS.md) | Caddy internal CA, Android trust/revoke & firewall rules | [局域网 HTTPS 与证书说明](docs/LAN-HTTPS.md) |
| [Architecture](docs/en/ARCHITECTURE.md) | Components, data flow, state machine & SQLite schema | [系统架构说明](docs/ARCHITECTURE.md) |

---

## Changelog

### v1.0.0
- Initial public release.
- Windows desktop shell (system tray + proportional scaling), LAN HTTPS web UI, and offline cold-start mobile PWA.
- Codex local quota, Antigravity quota (`agy` CLI), and optional backend-only DeepSeek balance support.
- 4-language live switcher (简体中文 / 繁體中文 / English / 日本語), local reset alerts, and Windows one-click setup wizard.

---

## Author & License

- Author: **RKzer**
- License: [MIT License](LICENSE)
