# LAN HTTPS & Certificates

Goal: Let your phone browser / PWA securely access Codex Clock running on your Windows PC over local Wi-Fi HTTPS—no public domain, VPS, or port forwarding required.

## 1. Network Topology

```text
Mobile Browser / PWA
   │  https://<LAN-IP>:8443   (Caddy listens on LAN IP only)
   ▼
Caddy (Internal CA, TLS termination & same-origin reverse proxy)
   │  http://127.0.0.1:8787   (loopback only)
   ▼
FastAPI + SQLite (Windows host)
   ▲  http://127.0.0.1:8787
Collector (Windows host)
```

- FastAPI binds strictly to `127.0.0.1:8787` and is never exposed directly to LAN.
- Collector communicates with FastAPI directly over loopback.
- PWA calls same-origin relative `/api/v1/...` routes (no CORS needed).
- SQLite and local AI credentials never leave your Windows PC.

## 2. Start & Stop

```powershell
powershell -ExecutionPolicy Bypass -File scripts\get_caddy.ps1
powershell -ExecutionPolicy Bypass -File scripts\start_lan_stack.ps1
```

WLAN IPv4 is auto-detected; pass `-LanHost 192.168.1.100 -HttpsPort 8443` to override explicitly. Stop managed processes with `scripts\stop_lan_stack.ps1`.

## 3. Root Certificate Trust & Revocation

### Windows (Current User)
- Install: `powershell -ExecutionPolicy Bypass -File scripts\install_windows_ca.ps1` (current-user Root store, no admin required).
- Revoke: `powershell -ExecutionPolicy Bypass -File scripts\uninstall_windows_ca.ps1`.

### Android Phone
1. Export the public certificate (never the private key):
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\export_lan_ca.ps1
   ```
   Output: `certs\CodexClock-LAN-RootCA.crt`.
2. Transfer to phone via `https://<LAN-IP>:8443/ca.crt` or USB cable.
3. Install in Android **Settings → Security → Encryption & credentials → Install a certificate → CA certificate**.
4. Revoke anytime under **Trusted credentials → User → `Caddy Local Authority` → Remove**.

### Private Key Safety
Caddy private keys live solely in `.runtime\caddy\...` and are never copied to `certs/` or served by `/ca.crt`. If compromised, stop Caddy, delete `.runtime\caddy`, restart to generate a fresh CA, and revoke the old CA on your devices.

## 4. Scoped Windows Firewall Rule

Never disable Windows Firewall. Allow only your single phone IPv4 to TCP `8443` (Administrator PowerShell):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\firewall_lan.ps1 -PhoneIP 192.168.1.50 -HttpsPort 8443
```

Check status (`-Status`) or remove (`-Remove`) anytime. Re-run with the new IP whenever your phone's LAN IP changes.
