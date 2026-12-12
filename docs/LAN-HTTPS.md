# 局域网 HTTPS 与证书说明

目标：让同一局域网内的手机浏览器 / PWA 通过 HTTPS 安全访问 Windows 本机运行的 Codex Clock，无需公网域名、VPS 或端口映射。

## 1. 网络结构

```text
手机浏览器 / PWA
   │  https://<LAN-IP>:8443   （仅 Caddy 监听局域网 IP）
   ▼
Caddy（内部 CA，TLS 终止与同源反向代理）
   │  http://127.0.0.1:8787   （仅本机 loopback）
   ▼
FastAPI + SQLite（Windows 本机）
   ▲  http://127.0.0.1:8787
Collector（Windows 本机）
```

- FastAPI 始终绑定 `127.0.0.1:8787`，不直接暴露到局域网。
- Collector 直接通过 `http://127.0.0.1:8787` 上传数据，不经过 Caddy。
- PWA 全部请求同源相对路径 `/api/v1/...`，无需配置跨域（CORS）。
- SQLite 与本地 AI 登录凭据不离开本机 Windows。

## 2. 启动与停止

下载便携版 Caddy 并启动局域网栈：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\get_caddy.ps1
powershell -ExecutionPolicy Bypass -File scripts\start_lan_stack.ps1
```

默认自动检测当前 WLAN 网卡的 IPv4，也可通过 `-LanHost` 手动指定：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start_lan_stack.ps1 -LanHost 192.168.1.100 -HttpsPort 8443
```

停止托管进程：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\stop_lan_stack.ps1
```

## 3. 证书安装与撤销

### 3.1 Windows 当前用户信任

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_windows_ca.ps1
```

安装到**当前用户**受信任根证书存储，无需管理员权限。撤销命令：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\uninstall_windows_ca.ps1
```

### 3.2 手机安装根证书（Android）

1. 导出局域网公钥证书（不含私钥）：
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\export_lan_ca.ps1
   ```
   输出路径：`certs\CodexClock-LAN-RootCA.crt`（脚本同时会校验是否为纯公钥证书并显示证书有效期）。
2. 将公钥证书传到手机（任选其一）：
   - 手机浏览器直接访问 `https://<LAN-IP>:8443/ca.crt` 下载；
   - 或用 USB 数据线将 `certs\CodexClock-LAN-RootCA.crt` 复制到手机。
3. 在 Android 系统设置中导入：
   - 设置 → 安全 / 加密与凭据 → 安装证书 → **CA 证书** → 选择 `CodexClock-LAN-RootCA.crt`。
4. 打开 Chrome / Edge 访问 `https://<LAN-IP>:8443/`，输入 `.env` 中的 `VIEW_TOKEN` 即可添加到主屏幕安装为 PWA。

### 3.3 Android 撤销根证书

设置 → 安全 / 加密与凭据 → 受信任的凭据 / 用户凭据 → 删除 `Caddy Local Authority`。

### 3.4 私钥安全

- Caddy 私钥仅保存在 `.runtime\caddy\pki\...` 与 `.runtime\caddy\certificates\...\.key`，**绝不**复制到 `certs/`，`/ca.crt` 路由也会拒绝任何包含私钥标记的文件。
- 如怀疑私钥泄露：停止 Caddy、删除 `.runtime\caddy`，重新启动即可生成新 CA，并在手机端撤销旧根证书后重新导入。

## 4. Windows 防火墙配置

不要关闭 Windows 防火墙。使用管理员 PowerShell 仅放行单个手机 IP 到 Caddy 的 `8443` 端口：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\firewall_lan.ps1 -PhoneIP 192.168.1.50 -HttpsPort 8443
```

规则同时限定：入站 TCP/8443、单一远端 IP、限定程序 `tools\caddy\caddy.exe`。脚本会拒绝 `0.0.0.0` 或广播地址。

查看 / 移除规则：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\firewall_lan.ps1 -Status
powershell -ExecutionPolicy Bypass -File scripts\firewall_lan.ps1 -Remove
```

## 5. 局域网 IP 变化处理

- 电脑 IP 变化后重启服务即可，Caddy 会自动为新 IP 签发含新 SAN 的叶子证书，手机无需重新导入根 CA（只需访问新 IP 地址并重新添加书签/快捷方式）。
- 手机 IP 变化后，重新执行 `scripts\firewall_lan.ps1 -PhoneIP <新手机IP>` 更新放行规则。

## 6. 常见问题排查

| 现象 | 检查方向 |
| --- | --- |
| 浏览器提示证书不受信任 | 确认手机已导入最新 `CodexClock-LAN-RootCA.crt` 到用户 CA，且访问 IP 与当前 Caddy 监听 IP 一致 |
| 电脑本机可打开、手机无法连接 | 检查同一 Wi-Fi、Windows 防火墙 `8443` 规则的手机 IP 是否匹配、路由器是否开启 AP 隔离 |
| `8443` 端口被占用 | 运行 `Get-NetTCPConnection -LocalPort 8443` 或通过 `-HttpsPort` 更换端口 |
| 无法安装 PWA | 必须使用受信任 HTTPS 访问（`localhost` 除外）；核对 `manifest.webmanifest` 与 Service Worker 注册状态 |
