# Codex Clock 错误码与故障排查文档

> 快速定位 Collector 退出码、接口 HTTP 状态码与 Windows/手机端常见异常。

---

## 1. Collector 错误类型（`kind`）与退出码（`ExitCode`）

可在界面提示、`.runtime/collector-state/collector.log` 或运行 `python -m codex_clock_collector doctor` 中看到：

| ExitCode | `kind` | 含义 | 排查与解决 |
| --- | --- | --- | --- |
| `0` | — | 正常完成 | 无需处理 |
| `1` | `internal` | 未预期的内部异常 | 查看 `.runtime/collector-state/collector.log` 完整堆栈 |
| `2` | `config` | `.env` 或环境变量缺失/格式错误 | 检查 `CODEX_CLOCK_SERVER`、`UPLOAD_TOKEN`、`STALE_AFTER_SECONDS` 等字段 |
| `3` | `codex_not_found` | 未找到 `codex` CLI 或 `.env` 里写死了旧版路径 | 若报错 `CODEX_CLOCK_CODEX_PATH does not point to a file`，多为 Microsoft Store 更新后 `WindowsApps\OpenAI.Codex_*` 版本号变化所致；注释掉 `.env` 中的 `CODEX_CLOCK_CODEX_PATH` 即可自动定位最新版 Store 桌面端 |
| `3` | `agy_not_found` | 未找到 Antigravity CLI（`agy`） | 运行 `irm https://antigravity.google/cli/install.ps1 | iex`，或设置 `CODEX_CLOCK_AGY_PATH` |
| `4` | `app_server` | `codex app-server` 或 `agy usage` 启动/运行/超时失败 | 检查代理是否开启、CLI 本身能否单独执行；适当调大 `CODEX_CLOCK_APP_SERVER_TIMEOUT` |
| `5` | `not_logged_in` | CLI 进程可达但当前未登录账号 | 终端分别执行 `codex login` 或 `agy login` 重新授权 |
| `6` | `rate_limit_parse` | 上游返回结构缺少预期窗口或数值越界 | 终端直接运行 `agy usage --json` 或 `verification/probe_app_server.py` 核对原始返回 |
| `6` | `time_unit` | `resetsAt` 时间戳单位异常（如预期秒却收到 13 位毫秒） | 检查上游 CLI 版本变更并对照 `ratelimits.py` 解析规则 |
| `7` | `upload` | 上传到 `127.0.0.1:8787` 失败 | 检查后端 FastAPI 是否启动、`UPLOAD_TOKEN` 与 `.env` 是否一致 |
| `8` | `locked` | 已有另一个 Collector 持有 `collector.lock` | 不要重复启动第二个采集器；先执行 `Stop Codex Clock.cmd` 再重开 |

---

## 2. HTTP / API 状态码

| HTTP 状态码 | 场景 | 原因与处理 |
| --- | --- | --- |
| `401` | 访问 `/api/v1/status`、`/providers` 等 | `VIEW_TOKEN` 错误或已更换；或 Collector 的 `UPLOAD_TOKEN` 与后端 `.env` 不一致 |
| `404` | 访问 `/api/v1/providers/{id}/status` | 未知的 `provider_id`（当前仅支持 `antigravity`、`deepseek`） |
| `422` | `POST /api/v1/status` | 上传快照缺少 `five_hour` 和 `weekly` 窗口，或时间戳缺少时区 |
| `502` / `503` | 手机访问 `https://<LAN-IP>:8443/api/v1/...` | Caddy 已运行但本机 `127.0.0.1:8787` FastAPI 后端未启动或崩溃，检查 `.runtime/backend.err.log` |

---

## 3. Windows 桌面与系统常见故障

### 3.1 `WinError 10013`（端口 8787 绑定失败）
- **原因**：Windows NAT（`winnat`）或 Docker/WSL 动态保留了 8787 附近端口。
- **排查**：
  ```powershell
  netsh interface ipv4 show excludedportrange protocol=tcp
  ```
- **解决**：管理员 PowerShell 执行 `Restart-Service winnat`，或重启系统，或修改后端监听端口。

### 3.2 低完整性会话报错 / 托盘图标出不来
- **现象**：桌面弹出低完整性提示，或系统托盘无图标 / `Shell_NotifyIcon error 5`。
- **解决**：不要从受限低完整性终端直接拉起 `.venv\Scripts\python.exe`；从资源管理器双击 `Start Codex Clock.vbs` 或桌面图标，启动脚本会自动选择 Medium Integrity 的系统 Python。

### 3.3 桌面端更新代码后界面没变 / 点按钮没反应
- **原因**：旧后台进程未退出，或桌面 WebView2 缓存了旧脚本。
- **解决**：先右键托盘 → **「退出 Codex Clock」**（或双击 `Stop Codex Clock.cmd`），再重新双击桌面图标。如仍异常，可退出后仅清理 `%LOCALAPPDATA%\CodexClock\webview-v10\EBWebView\Default\Cache` 和 `Code Cache`（保留 `Local Storage` 以免丢失令牌）。

---

## 4. 手机端 PWA 常见故障

| 现象 | 先查命令 / 位置 | 解决 |
| --- | --- | --- |
| `Failed to fetch` / 无法打开页面 | 手机浏览器直接访问 `https://<LAN-IP>:8443/api/v1/health` | 检查电脑 Caddy 是否运行、手机 IP 是否变更、是否触发路由器 AP 隔离、防火墙 `8443` 规则是否匹配当前手机 IP |
| 提示「不是安全链接」 | Android 系统 CA 凭据 | 重新导入 `certs\CodexClock-LAN-RootCA.crt` 到系统信任的 CA 证书 |
| 同步提示「电脑采集器未运行」 | 电脑端 `.runtime/collector-state/collector.log` | 检查托盘状态是否正常，重新通过 `Start Codex Clock.vbs` 启动完整栈 |
| DeepSeek 显示「余额查询失败」 | `.env` 与后端日志 `.runtime/backend.err.log` | 检查 `DEEPSEEK_BALANCE_API_KEY` 是否有效、电脑网络能否连通 `https://api.deepseek.com/user/balance` |
