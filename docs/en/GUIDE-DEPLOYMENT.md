# Codex Clock Deployment Guide

> Platform: Windows 10 / 11 local deployment serving the desktop app (with tray), LAN web UI, and offline mobile PWA.  
> Related: [Usage Guide](GUIDE-USAGE.md) · [LAN HTTPS & Certificates](LAN-HTTPS.md) · [Troubleshooting](GUIDE-ERRORS.md)

---

## 1. Prerequisites

1. **Python 3.11+** (select `Add python.exe to PATH` during setup).
2. **.NET Desktop Runtime 8 / 9 / 10** and **Microsoft Edge WebView2 Runtime** (required for the desktop window).
3. **AI Sources**:
   - **Codex**: Install the official `codex` CLI or Microsoft Store Codex app and sign in once (`codex login`).
   - **Antigravity (optional)**: Install the official `agy` CLI:
     ```powershell
     irm https://antigravity.google/cli/install.ps1 | iex
     ```
     Verify `agy login --status` shows you are signed in.
   - **DeepSeek (optional)**: Prepare a DeepSeek API key if you want live account balance instead of the placeholder view.

---

## 2. One-Click Setup (Recommended)

Double-click **`Setup Codex Clock.cmd`** in the project root (or run `powershell -ExecutionPolicy Bypass -File scripts\setup_wizard.ps1`).

The wizard automatically:
1. Unblocks downloaded files (`Unblock-File`) so Windows shortcuts and scripts launch without publisher warnings;
2. Creates `.env` with random `UPLOAD_TOKEN` and `VIEW_TOKEN`, creates `.venv`, and installs backend + desktop packages;
3. Downloads portable Caddy (`tools\caddy\caddy.exe`);
4. Boots the local stack, trusts the LAN root CA for the current Windows user, and exports the public certificate `certs\CodexClock-LAN-RootCA.crt`;
5. Prompts for your phone's Wi-Fi IPv4 to install a scoped inbound firewall rule on TCP `8443` (press Enter to skip for desktop-only use);
6. Creates **Desktop** and **Start Menu** shortcuts with the Clock icon.

---

## 3. Optional `.env` Settings

```text
# Leave blank to auto-detect PATH -> newest Microsoft Store OpenAI.Codex -> bundled CLI
# CODEX_CLOCK_CODEX_PATH=

# Leave blank to auto-detect PATH and %LOCALAPPDATA%\agy\bin\agy.exe
# CODEX_CLOCK_AGY_PATH=

# Optional: enable live DeepSeek balance (stays on PC backend only, never sent to phone)
# DEEPSEEK_BALANCE_API_KEY=sk-...
DEEPSEEK_REFRESH_SECONDS=300
```

> **Security**: Never commit, share, or screenshot your `.env` file.

---

## 4. Phone LAN HTTPS & PWA Installation

1. **Allow your phone IP on port `8443`** (Administrator PowerShell, if skipped during setup):
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\firewall_lan.ps1 -PhoneIP <phone-lan-ip>
   ```
2. **Install & trust the public root CA on Android**:
   - Download `https://<PC-LAN-IP>:8443/ca.crt` directly on your phone (or copy `certs\CodexClock-LAN-RootCA.crt` over USB—never copy private keys).
   - Go to **Settings → Security → Encryption & credentials → Install a certificate → CA certificate** and select `CodexClock-LAN-RootCA.crt`.
3. **Install the PWA**:
   - Ensure your phone is on the **same Wi-Fi** with **phone VPN turned off** (or LAN bypassed).
   - Open `https://<PC-LAN-IP>:8443/` in Chrome/Edge, enter `VIEW_TOKEN` from `.env`, and tap **Add to Home screen / Install app**.
