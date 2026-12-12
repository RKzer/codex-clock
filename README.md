<div align="center">

# 🕐 Codex Clock

**一款由 RKzer 独立制作的 Windows 本机多 AI 额度观察器**

`Windows 10 / 11` · `v1.0.0` · `个人项目` · `MIT License`

**简体中文** | [English](README.en.md)

</div>

---

无需云服务器、无需常驻 Docker；所有凭证与额度采集都在你自己的 Windows 电脑本机完成，同时提供 **Windows 桌面客户端（含系统托盘）**、**局域网网页端** 与 **手机离线 PWA**，让你离开电脑屏幕也能随手看一眼剩余额度与重置倒计时。

---

## 软件预览

<table>
  <tr>
    <td width="68%" align="center">
      <img src="docs/assets/preview-desktop.png" alt="Windows 桌面端 - 本地额度" />
      <br /><sub>Windows 桌面端 · 本地 Codex 额度</sub>
    </td>
    <td width="32%" align="center">
      <img src="docs/assets/preview-mobile.png" alt="手机 PWA - 本地额度" />
      <br /><sub>手机离线 PWA · 本地额度</sub>
    </td>
  </tr>
  <tr>
    <td colspan="2" align="center">
      <img src="docs/assets/preview-more-ai.png" alt="更多 AI 切换 - Antigravity / DeepSeek" width="82%" />
      <br /><sub>更多 AI · 右上角切换 Antigravity 与 DeepSeek</sub>
    </td>
  </tr>
</table>

---

## 开发背景

Codex 和 Antigravity 实际有可以返回额度的命令，但平时查看会比较麻烦。同时，怎么做到离开屏幕前还能简单看一眼额度用了多少、什么时候重置？

这个项目的初衷就是为了方便。我不想每次都打开 Codex、点进对应页面才能看到，也不想只能在电脑上看。休息的时候，身边一般就是手机——于是我做了这个软件：由电脑本机获取额度与重置倒计时，通过局域网 HTTPS 传到手机上，手机新建 PWA 桌面图标，点开就能直接查看剩余额度和倒计时。

不过因为设备原因，目前做的测试很少：身边只有一台 iQOO 手机，也仅在 Windows 11 上测试过；时间关系，很多功能还没有开发得非常完全。希望给同样需要类似功能的人一个简单的参考。

---

## 核心功能

- **多端统一体验**
  - **Windows 桌面客户端**：`pywebview` + Edge WebView2 + `pystray` 系统托盘；支持窗口尺寸等比缩放、关闭隐藏到托盘（后台服务继续供手机访问）与一键完整退出。
  - **手机离线 PWA**：与桌面共用同一套前端界面，Service Worker（Cache First）+ `localStorage` 支持**电脑离线时冷启动**查看上次缓存并继续倒计时。
  - **局域网网页端**：通过便携版 Caddy 自动提供局域网 HTTPS 反代，FastAPI 后端仅监听 `127.0.0.1:8787`。
- **多 AI 额度与余额查看**
  - **本地（Codex）**：通过 `codex app-server` 官方只读接口采集 5 小时额度与每周额度、剩余百分比与真实重置倒计时；自动跟踪 Microsoft Store 最新版 `OpenAI.Codex`、`PATH` 与本地 CLI。
  - **更多 AI（右上角带图标切换）**：
    - **Antigravity**：通过官方 `agy` CLI（`agy usage --output-format json`）自动采集 5 小时与每周额度，与 Codex 共用同一套同步体验。
    - **DeepSeek**：可选在 `.env` 配置 `DEEPSEEK_BALANCE_API_KEY`，由本机后端只读查询 `GET https://api.deepseek.com/user/balance`（5 分钟缓存，密钥绝不下发到手机）；未配置时展示占位视图。
- **多语言、通知与个性化设置**
  - **4 语言实时切换**：设置页内置自定义暖纸胶囊下拉框，支持 **简体中文（默认）**、**繁體中文**、**English**、**日本語**，即时生效并按设备保存在浏览器本地。
  - **额度倒计时通知**：默认关闭；开启后可为 5 小时 / 每周额度分别设置恢复前提醒时间，手机端额外提供常驻状态栏倒计时开关。
  - **桌面偏好**：独立的「窗口大小」等比缩放设置与关闭窗口行为设置（默认最小化到托盘保持服务运行）。

---

## 系统架构

> 详细数据流、状态机与 SQLite 表结构请参阅：[系统架构说明](docs/ARCHITECTURE.md)

```text
Codex CLI / Store App   ──┐
Antigravity CLI (agy)   ──┼─► Collector (Windows Python)
                          │        │  POST (UPLOAD_TOKEN)
                          │        ▼
DeepSeek /user/balance  ──┼─► FastAPI + SQLite (127.0.0.1:8787)
                          │        ▲  GET / POST refresh (VIEW_TOKEN)
                          │        ├── Windows 桌面窗口 (pywebview + 托盘)
                          │        └── Caddy (<LAN-IP>:8443, TLS)
                          │                 ▲
                          │                 └── 手机 PWA (Service Worker 离线外壳)
```

---

## 快速开始（Windows 一键部署）

> 完整分步教程与排错请参阅：[部署流程教程](docs/GUIDE-DEPLOYMENT.md) · [局域网 HTTPS 与证书说明](docs/LAN-HTTPS.md) · [手动 / Docker 部署说明](docs/DEPLOYMENT.md)

### 环境要求

- Windows 10 / 11（目前在 Windows 11 实测通过）
- **Python 3.11+**（安装时勾选 `Add python.exe to PATH`）
- **Microsoft Edge WebView2 Runtime** 与 **.NET Desktop Runtime 8+**（桌面窗口必需）
- 已安装并登录 **Codex**（Microsoft Store 桌面端或 `codex` CLI）；如需 Antigravity 额度则额外安装官方 `agy` CLI

### 一键初始化

1. 下载本仓库压缩包并解压（或 `git clone`）。
2. 双击根目录的 **`Setup Codex Clock.cmd`**（或在 PowerShell 运行 `powershell -ExecutionPolicy Bypass -File scripts\setup_wizard.ps1`）。
3. 向导会自动完成：
   - 清除从 GitHub 下载解压后的 Windows 安全警告标记（`Unblock-File`）；
   - 检查运行环境、创建 `.venv` 并安装依赖；
   - 生成随机 `UPLOAD_TOKEN` / `VIEW_TOKEN` 写入本机 `.env`；
   - 自动下载便携版 Caddy 并启动本机后台栈；
   - 在 Windows 当前用户信任局域网根证书，并导出公钥证书 `certs\CodexClock-LAN-RootCA.crt`；
   - 按你输入的手机局域网 IP 添加 Windows 防火墙放行规则（仅放行单个手机 IP 到 `8443`，不关闭防火墙）；
   - 创建**桌面与开始菜单快捷方式**（自带时钟图标，双击无黑框、无安全警告）。

---

## 日常使用（代理 / 后台软件要求必读）

> 完整操作说明、多语言切换与手机配对步骤请参阅：[日常使用流程](docs/GUIDE-USAGE.md) · 遇到异常请参阅：[错误码与故障排查文档](docs/GUIDE-ERRORS.md)

### 1. 网络代理（VPN）与客户端开启要求

| 组件 / 设备 | 是否需要开启 VPN / 代理 | 是否需要常驻打开对应客户端 | 说明 |
| --- | --- | --- | --- |
| **Windows 电脑端** | **需要**（访问 OpenAI / Google） | 仅需运行 **Codex Clock** | 所有上游额度采集均由电脑本机发起，需确保电脑端网络可访问 OpenAI（Codex）与 Google（Antigravity） |
| **手机端（PWA / 浏览器）** | **不需要** | 不需要 | 手机只访问电脑的局域网地址 `https://<电脑局域网IP>:8443`；**若手机开启了全局 VPN，请关闭手机 VPN 或放行局域网网段**，否则可能连不上电脑 |
| **Codex 桌面端 / CLI** | 跟随电脑代理 | **不需要（重启后也不用开）** | 登录态由 Codex 持久化保存在本机，**电脑重启后直接开代理 + 开 Codex Clock 即可采集**，无需打开 Codex 客户端（仅在账号登出或会话过期时需重新登录一次） |
| **Antigravity 桌面端 / CLI** | 跟随电脑代理 | **不需要（重启后也不用开）** | 登录态由官方 `agy` CLI 持久化保存在本机，**电脑重启后直接开代理 + 开 Codex Clock 即可采集**，无需打开 Antigravity 客户端（仅在会话过期时需重新执行 `agy login`） |
| **DeepSeek（可选）** | **不需要** | **不需要** | 电脑后端直连 `https://api.deepseek.com/user/balance`（仅当 `.env` 配置了 `DEEPSEEK_BALANCE_API_KEY` 时启用） |

### 2. 启动、后台驻留与退出

1. 确保**电脑端**网络代理已开启（手机端无需开 VPN，与电脑在同一 Wi-Fi 下即可）。
2. 双击桌面 **Codex Clock** 图标（或开始菜单搜索 `Codex Clock` / 运行 `Start Codex Clock.vbs`）启动。
3. **后台运行机制**：点击桌面窗口右上角 `×` 默认**最小化到系统托盘**，后台的 FastAPI、Caddy、Collector 会持续运行，手机随时可打开查看或点击「同步」。
4. **手机配对**（首次一次即可，详见 [局域网 HTTPS 与证书说明](docs/LAN-HTTPS.md)）：
   - 手机浏览器打开 `https://<电脑局域网IP>:8443/ca.crt` 下载并信任根证书（或数据线拷贝 `certs\CodexClock-LAN-RootCA.crt`）；
   - 打开 `https://<电脑局域网IP>:8443/`，输入 `.env` 中的 `VIEW_TOKEN`，通过浏览器菜单「添加到主屏幕 / 安装应用」安装 PWA。
5. **完整退出**：右键系统托盘时钟图标 → **「退出 Codex Clock」**，或双击 `Stop Codex Clock.cmd`。停止后台后，手机 PWA 仍可**离线冷启动**查看上次缓存并继续倒计时。

---

## 可选配置（`.env`）

复制 `.env.example` 为 `.env`（`Setup Codex Clock.cmd` 会自动生成）：

| 变量 | 说明 |
| --- | --- |
| `UPLOAD_TOKEN` / `VIEW_TOKEN` | 上传令牌与只读查看令牌（必须不同，至少 16 字符） |
| `CODEX_CLOCK_CODEX_PATH` | 可选，留空时自动检测 `PATH` → Microsoft Store 最新版 `OpenAI.Codex` → 本地捆绑 CLI |
| `CODEX_CLOCK_AGY_PATH` | 可选，留空时自动检测 `PATH` 与 `%LOCALAPPDATA%\agy\bin\agy.exe` |
| `DEEPSEEK_BALANCE_API_KEY` | 可选，仅保存在本机后端用于查询 DeepSeek 余额；留空则为占位模式 |
| `STALE_AFTER_SECONDS` | 超过该秒数未成功采集则标记数据过期（默认 `900`） |

---

## 安全边界

- **绝不读取或上传 Codex / Antigravity 本地凭据文件**，只调用官方只读查询命令。
- **令牌严格分离**：`UPLOAD_TOKEN` 仅限本机采集器；手机端只持有只读 `VIEW_TOKEN`。
- **DeepSeek API Key 仅驻留本机后端**，绝不写入 SQLite、日志、PWA 或 `localStorage`。
- **FastAPI 仅绑定 `127.0.0.1:8787`**；局域网仅通过 Caddy 暴露，且防火墙规则限定单一手机 IP。
- **Service Worker 永不缓存 `/api/` 私人响应**；`/ca.crt` 仅提供公钥证书，绝不暴露私钥。

---

## 运行测试

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_tests.ps1
```

---

## 文档总览

| 文档 | 说明 | 英文版 |
| --- | --- | --- |
| [部署流程教程](docs/GUIDE-DEPLOYMENT.md) | Windows 一键部署、依赖安装与手机配对 | [Deployment Guide](docs/en/GUIDE-DEPLOYMENT.md) |
| [日常使用流程](docs/GUIDE-USAGE.md) | 代理/后台要求、三页面功能、语言切换与离线 PWA | [Usage Guide](docs/en/GUIDE-USAGE.md) |
| [错误码与故障排查文档](docs/GUIDE-ERRORS.md) | Collector 退出码、HTTP 状态码与常见问题 | [Troubleshooting](docs/en/GUIDE-ERRORS.md) |
| [局域网 HTTPS 与证书说明](docs/LAN-HTTPS.md) | Caddy 内部 CA、手机信任与撤销、防火墙规则 | [LAN HTTPS & Certs](docs/en/LAN-HTTPS.md) |
| [系统架构说明](docs/ARCHITECTURE.md) | 模块架构、数据流、状态机与 SQLite 表结构 | [Architecture](docs/en/ARCHITECTURE.md) |
| [手动 / Docker 部署说明](docs/DEPLOYMENT.md) | 手动分步与可选 Docker Compose 部署 | — |

---

## 更新日志

### v1.0.0
- 首个正式开源版本。
- 支持 Windows 桌面客户端（含托盘与等比缩放）、局域网 HTTPS 网页端与手机离线冷启动 PWA。
- 支持 Codex 本地额度、Antigravity 额度（`agy` CLI）与 DeepSeek 账户余额（可选后端配置）。
- 支持 简体中文 / 繁體中文 / English / 日本語 实时切换、倒计时提醒通知与一键部署向导。

---

## 作者与协议

- 作者：**RKzer**
- 开源协议：[MIT License](LICENSE)
