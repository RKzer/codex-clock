# Caddy LAN HTTPS

`Caddyfile` 只做一件事：把局域网 IP 的 8443 HTTPS 转发到
`127.0.0.1:8787` 的 FastAPI。

```caddyfile
{
  admin off
  auto_https disable_redirects
  persist_config off
  storage file_system {
    root "{$CODEX_CLOCK_CADDY_DATA}"
  }
}

https://{$CODEX_CLOCK_LAN_HOST}:{$CODEX_CLOCK_HTTPS_PORT:8443} {
  bind {$CODEX_CLOCK_LAN_HOST}
  tls internal
  reverse_proxy 127.0.0.1:{$CODEX_CLOCK_BACKEND_PORT:8787}
}
```

- 没有写死 IP；`CODEX_CLOCK_LAN_HOST` 由启动脚本检测或传参。
- `bind` 保证只监听 LAN IP，不监听 `0.0.0.0`。
- `auto_https disable_redirects` 保留内部证书自动化，但不额外开 80 端口。
- `persist_config off` 避免 Caddy 尝试写无权限的 `%APPDATA%\Caddy`。
- 数据目录 `.runtime\caddy` 保存根 CA 与私钥；**严禁提交到版本库**。
- Caddy 启动时会尝试把根证书装进 Windows 信任库；在受限环境可能失败，
  因此提供 `scripts\install_windows_ca.ps1` 手动安装（当前用户 Root）。
