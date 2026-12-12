# Codex Clock Usage Guide

> First-time setup: [Deployment Guide](GUIDE-DEPLOYMENT.md) · [LAN HTTPS & Certificates](LAN-HTTPS.md)  
> Errors & fixes: [Troubleshooting](GUIDE-ERRORS.md)

---

## 1. Proxy / VPN & Background Client Rules

- **Proxy / VPN on PC only — NO VPN needed on your phone**:
  - All upstream quota checks (Codex / Antigravity) run on your Windows PC. Make sure your PC network/proxy can reach OpenAI and Google.
  - Your phone connects only to your PC's local LAN address (`https://<PC-LAN-IP>:8443`). **If your phone runs a global VPN, disable it or exempt LAN subnets**, otherwise LAN access may be blocked.
- **Codex Desktop / CLI does NOT need to be open (even after rebooting your PC)**:
  - Once you have signed in initially, Codex persists its login state locally. **After any PC reboot, simply turn on your proxy and launch Codex Clock**—no need to open Codex Desktop. You only need to sign in again if the session expires or you log out.
- **Antigravity Desktop / CLI does NOT need to be open (even after rebooting your PC)**:
  - Once signed in via the official `agy` CLI (`agy login --status`), its OAuth state is persisted locally as well. **After a PC reboot, simply turn on your proxy and launch Codex Clock**—no need to open Antigravity (only re-run `agy login` if the session expires).
- **DeepSeek (optional) does NOT need a VPN**:
  - When `DEEPSEEK_BALANCE_API_KEY` is configured in `.env`, the local backend queries `https://api.deepseek.com/user/balance` directly.

---

## 2. Launching, System Tray & Full Exit

1. Turn on your **PC** proxy/VPN (if required in your network). Phone needs no VPN—just the same Wi-Fi.
2. Double-click the Desktop **Codex Clock** icon (or launch `Codex Clock` from Start Menu / `Start Codex Clock.vbs`).
3. A clock icon in the Windows system tray confirms FastAPI, Caddy, and Collector are active.
4. **Close vs. Exit**:
   - Clicking window `×` **minimizes to the system tray** by default (background services keep running for your phone).
   - Double-click the tray icon to restore the window; right-click to check status, open in browser, or choose **Exit Codex Clock** to stop all managed background services.
   - You can also double-click `Stop Codex Clock.cmd` in the project root to stop managed services cleanly.

---

## 3. Three Pages Overview

| Page | Purpose | Highlights |
| --- | --- | --- |
| **Local** | Codex 5-hour & weekly quotas | Remaining %, absolute reset countdown, last sync timestamp, and **Sync** button |
| **More AI** | Extra AI providers | Top-right icon dropdown switches between **Antigravity** (5h/weekly quota) and **DeepSeek** (balance or placeholder) |
| **Settings** | Language, alerts & desktop behavior | UI language switcher, reset countdown alerts, Window Size scaling, and close-to-tray behavior (desktop only) |

### Switching Display Language
Open **Settings → Language** to switch immediately between **简体中文 (default)**, **繁體中文**, **English**, and **日本語**. The preference is stored per device in browser `localStorage` without restarting.

---

## 4. How Sync Works

- Clicking **Sync** on **Local** or **More AI → Antigravity** posts a refresh request to the PC backend:
  - The local `Collector` runs `codex.exe` / `agy.exe`, writes the fresh snapshot to SQLite, and the UI updates automatically.
  - A **10-second throttle** protects upstream endpoints from rapid repeated clicks.
- Clicking **Sync** on **DeepSeek** triggers a backend read of `GET /user/balance` (30-second throttle, 5-minute cache).

---

## 5. Offline Mobile PWA

- Even when your Windows PC is shut down or Codex Clock is exited, the installed mobile PWA cold-starts directly from its Service Worker shell and `localStorage` snapshot, continuing the countdown while clearly marking the status as **Cached**.
