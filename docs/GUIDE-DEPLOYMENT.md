# Codex Clock 部署流程教程

> 适用环境：Windows 10/11 本机部署，提供网页端、Windows 桌面客户端（含系统托盘）与局域网手机 PWA 访问。

---

## 1. 环境准备

1. **Python 3.11+**（建议安装时勾选 `Add python.exe to PATH`；如项目目录带有 Windows Low Integrity 标记，启动脚本会自动切换到 Medium Integrity 系统 Python）。
2. **Windows Desktop Runtime 8 / 9 / 10** 与 **Microsoft Edge WebView2 Runtime**（桌面窗口必需）。
3. **AI 数据源准备**：
   - **Codex**：已安装 `codex` CLI 或 Codex 桌面端，且执行过 `codex login`。
   - **Antigravity（可选）**：安装官方 `agy` CLI：
     ```powershell
     irm https://antigravity.google/cli/install.ps1 | iex
     ```
     安装后确认 `agy login --status` 显示已登录 Google OAuth。
   - **DeepSeek（可选）**：如需展示实际余额（而非占位），准备一个 DeepSeek API Key。

---

## 2. 一键初始化（推荐）

双击项目根目录的 `Setup Codex Clock.cmd`（或运行 `powershell -ExecutionPolicy Bypass -File scripts\setup_wizard.ps1`），向导会自动完成虚拟环境安装、生成 `.env` 随机令牌、下载 Caddy、导出局域网公钥证书、配置防火墙与创建桌面快捷方式。

如需手动分步配置，可按以下流程操作：

## 3. 手动初始化 `.env` 配置

1. 在项目根目录下，由 `.env.example` 生成或复制 `.env`（或运行 `python scripts\init_env.py` 自动生成随机令牌）：
   - `UPLOAD_TOKEN`：Collector 上传令牌（仅后端与本机采集器使用，至少 16 位）。
   - `VIEW_TOKEN`：只读查看令牌（在桌面端自动注入，在手机 PWA 首次打开时输入）。
   - 两个令牌**必须不同**。
2. 如需要额外 AI 支持，可在 `.env` 中补充：
   ```text
   # 可选：显式指定 agy.exe 路径（留空则自动查 PATH 和 %LOCALAPPDATA%\agy\bin\agy.exe）
   # CODEX_CLOCK_AGY_PATH=C:\Users\你的用户名\AppData\Local\agy\bin\agy.exe

   # 可选：开启 DeepSeek 真实账户余额查询（仅保存在本机后端，绝不下发到手机）
   # DEEPSEEK_BALANCE_API_KEY=sk-...
   DEEPSEEK_REFRESH_SECONDS=300
   ```

> **安全注意**：不要把 `.env` 提交、截图或发给他人。

---

## 4. 首次启动与创建桌面快捷方式

1. 双击根目录的 `Start Codex Clock.vbs`（或运行 `powershell -ExecutionPolicy Bypass -File scripts\start_desktop.ps1`）。
2. 脚本会自动检查并初始化 `.venv`、启动本机后端（`127.0.0.1:8787`）、Caddy 局域网 HTTPS 反代（`<LAN-IP>:8443`）、Collector 采集器与桌面窗口。
3. 如需在桌面和开始菜单创建快捷方式：
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\install_windows_shortcuts.ps1
   ```

---

## 5. 手机端局域网 HTTPS 与 PWA 安装

1. **放行手机 IP 访问 `8443` 端口**（管理员 PowerShell）：
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\firewall_lan.ps1 -PhoneIP <手机Wi-Fi局域网IP>
   ```
2. **获取并信任局域网根证书**：
   - 运行 `scripts\export_lan_ca.ps1` 导出公钥证书 `certs\CodexClock-LAN-RootCA.crt`（切勿导出私钥）。
   - 手机可直接用浏览器访问 `https://<电脑局域网IP>:8443/ca.crt` 下载公钥证书，或通过数据线传输 `.crt` 文件，随后在系统「安全 / 加密与凭据 / 安装证书 -> CA 证书」中信任安装。
3. **打开并安装 PWA**：
   - 手机与电脑在同一局域网下，用 Chrome / Edge 访问 `https://<电脑局域网IP>:8443/`。
   - 输入 `.env` 中的 `VIEW_TOKEN`。
   - 点击浏览器菜单「添加到主屏幕 / 安装应用」，即可作为手机 PWA 离线冷启动使用。
