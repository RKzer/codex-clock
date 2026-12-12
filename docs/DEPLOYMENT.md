# 部署说明

本文件汇总 **Windows 本机日常部署**、**局域网 HTTPS 配置** 与 **可选 Docker 部署** 的参考信息。日常使用推荐使用根目录的一键部署向导 `Setup Codex Clock.cmd`（无需 Docker）。

## 1. Windows 一键部署（推荐）

前置要求：
- Windows 10 / 11
- Python 3.11+（安装时勾选 `Add python.exe to PATH`）
- Microsoft Edge WebView2 Runtime 与 .NET Desktop Runtime 8+
- 已登录的 Codex（CLI 或 Microsoft Store 桌面端）；如需 Antigravity 则额外安装官方 `agy` CLI

双击根目录 **`Setup Codex Clock.cmd`**，或在 PowerShell 运行：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup_wizard.ps1
```

向导会自动创建 `.venv`、生成随机令牌写入 `.env`、下载便携版 Caddy、启动后台栈、导出公钥根证书、配置单一手机 IP 的防火墙规则并创建快捷方式。

## 2. 手动分步部署

### 2.1 本机后端与采集器

```powershell
python scripts\init_env.py
powershell -ExecutionPolicy Bypass -File scripts\run_local.ps1
```

另开终端执行采集：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_collector.ps1 once
powershell -ExecutionPolicy Bypass -File scripts\run_collector.ps1 run
```

### 2.2 局域网 HTTPS（手机 PWA 访问）

FastAPI 仅监听 `127.0.0.1:8787`，由 Caddy 在本机局域网 IP 的 `8443` 端口提供 TLS 反代：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\get_caddy.ps1
powershell -ExecutionPolicy Bypass -File scripts\start_lan_stack.ps1
powershell -ExecutionPolicy Bypass -File scripts\install_windows_ca.ps1
powershell -ExecutionPolicy Bypass -File scripts\export_lan_ca.ps1
# 管理员 PowerShell，仅放行单个手机 IP：
powershell -ExecutionPolicy Bypass -File scripts\firewall_lan.ps1 -PhoneIP <phone-ip>
```

手机证书安装、撤销与故障排查详见 [LAN-HTTPS.md](LAN-HTTPS.md)。

### 2.3 Windows 桌面客户端

双击根目录 `Start Codex Clock.vbs`（或桌面快捷方式）即可启动桌面窗口并托管 FastAPI、Caddy、Collector。
桌面偏好设置（窗口大小、关闭窗口行为）保存在 `%APPDATA%\CodexClock\desktop-settings.json`，托管进程信息记录在 `.runtime\desktop-stack.json`，完整退出时仅清理自己启动的进程。

## 3. Docker（可选）

> 日常在 Windows 本机运行无需 Docker；仅在隔离部署或服务端容器化测试时使用。

```bash
cp .env.example .env
# 编辑 .env，设置随机的 UPLOAD_TOKEN 与 VIEW_TOKEN
docker compose up -d --build
docker compose logs -f
```

- 容器内监听 `8000`，默认映射至宿主机 `127.0.0.1:8787`（不直接暴露到局域网）。
- SQLite 数据持久化在 `./data`。
- 健康检查：`GET /api/v1/health`。

## 4. 环境变量一览

| 变量 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `UPLOAD_TOKEN` | 是 | 无 | 采集器上传令牌（≥16 字符） |
| `VIEW_TOKEN` | 是 | 无 | 前端只读查看令牌（≥16 字符，且与 `UPLOAD_TOKEN` 不同） |
| `CODEX_CLOCK_DB` | 否 | `data/codex_clock.sqlite3` | SQLite 数据库路径 |
| `CODEX_CLOCK_PWA_DIR` | 否 | `pwa` | PWA 静态资源目录 |
| `STALE_AFTER_SECONDS` | 否 | `900` | 超过该秒数未成功采集则标记 `stale` |
| `CODEX_CLOCK_SERVER` | 采集器必填 | `http://127.0.0.1:8787` | 后端基地址 |
| `CODEX_CLOCK_CODEX_PATH` | 否 | 空 | 可选显式 Codex CLI 路径（留空自动探测最新版） |
| `CODEX_CLOCK_AGY_PATH` | 否 | 空 | 可选显式 Antigravity CLI 路径（留空自动探测） |
| `DEEPSEEK_BALANCE_API_KEY` | 否 | 空 | 可选，仅本机后端使用的 DeepSeek 余额只读 API Key |
| `DEEPSEEK_REFRESH_SECONDS` | 否 | `300` | DeepSeek 余额缓存与后台刷新周期（秒） |
| `DEEPSEEK_TIMEOUT_SECONDS` | 否 | `10` | DeepSeek 请求超时（秒） |

生成随机令牌：

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

## 5. 安全核对表

- [ ] `UPLOAD_TOKEN` 与 `VIEW_TOKEN` 均为强随机值且互不相同；
- [ ] `.env`、`.runtime/`、`data/`、`certs/` 未提交到公共代码仓库；
- [ ] FastAPI 仅绑定 `127.0.0.1:8787`，局域网访问始终走 Caddy HTTPS；
- [ ] 防火墙仅放行单一手机 IP 到 `8443`，未关闭防火墙；
- [ ] 不在 URL、日志或公开截图中泄露令牌与私钥。
