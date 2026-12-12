"""Verify the LAN HTTPS certificate and chain without skipping validation."""

from __future__ import annotations

import json
import socket
import ssl
import sys
from pathlib import Path


def main() -> int:
    host = sys.argv[1] if len(sys.argv) > 1 else "127.0.0.1"
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 8443
    root = Path(sys.argv[3]) if len(sys.argv) > 3 else Path(".runtime/caddy/pki/authorities/local/root.crt")
    if not root.is_file():
        print(json.dumps({"ok": False, "error": "Caddy root CA not found", "root": str(root)}))
        return 2
    try:
        context = ssl.create_default_context(cafile=str(root))
        with socket.create_connection((host, port), timeout=8) as sock:
            with context.wrap_socket(sock, server_hostname=host) as tls:
                cert = tls.getpeercert()
                print(json.dumps({
                    "ok": True,
                    "host": host,
                    "port": port,
                    "tls": tls.version(),
                    "san": cert.get("subjectAltName"),
                    "issuer": cert.get("issuer"),
                    "not_after": cert.get("notAfter"),
                }, ensure_ascii=False))
                return 0
    except Exception as exc:  # noqa: BLE001 - diagnostic must report, not crash
        print(json.dumps({"ok": False, "host": host, "port": port, "error": f"{type(exc).__name__}: {exc}"}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
