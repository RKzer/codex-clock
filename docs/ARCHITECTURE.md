# 系统架构与数据流

## 1. 模块结构

```mermaid
flowchart LR
    subgraph Windows["Windows 本机"]
        CLI["Codex CLI / Store App<br/>codex.exe"]
        AGY["Antigravity CLI<br/>agy.exe"]
        COL["Collector<br/>discovery / app_server / antigravity<br/>ratelimits / scheduler / uploader"]
        CLI -->|"app-server stdio JSON-RPC"| COL
        AGY -->|"agy usage --output-format json"| COL
    end

    subgraph Server["本机后端（127.0.0.1:8787）"]
        API["FastAPI<br/>/api/v1/* + 托管 PWA"]
        DS["DeepSeek Balance Adapter<br/>可选，后端只读 5 分钟缓存"]
        DB[("SQLite WAL<br/>status_snapshot<br/>provider_snapshots")]
        API --> DB
        DS --> DB
    end

    COL -->|"POST /api/v1/status & providers<br/>UPLOAD_TOKEN"| API
    API --> DESKTOP["Windows 桌面端<br/>pywebview + 系统托盘"]
    API --> CADDY["Caddy LAN HTTPS<br/>&lt;LAN-IP&gt;:8443"]
    CADDY -->|"GET / POST refresh<br/>VIEW_TOKEN"| PWA["手机 PWA / 浏览器<br/>本地 / 更多 AI / 设置<br/>Service Worker + localStorage"]
```

## 2. 数据流

1. **Codex 采集**：采集器按优先级定位 `codex.exe`：`CODEX_CLOCK_CODEX_PATH` → `PATH` → Microsoft Store 最新版 `OpenAI.Codex` 注册表路径 → 本地 `.codex/.sandbox-bin/codex.exe`。每次采集启动短生命周期 `codex app-server`，握手后只读 `account/read` 与 `account/rateLimits/read`，提取 5 小时（300 分钟）与每周（10080 分钟）窗口。
2. **满额占位重置时间归一化**：Codex 满额时可能返回滚动的占位 `resetsAt ≈ now + windowDuration`。采集层的 `normalize_rolling_full_resets()` 会将其归一化为 `resets_at = null`，前端隐藏倒计时并提示“重置时间未返回”，绝不伪造倒计时。
3. **Antigravity 采集**：当系统存在 `agy.exe`（自动探测 `PATH` 与 `%LOCALAPPDATA%\agy\bin\agy.exe`）时，采集器调用 `agy usage --output-format json` 并聚合 5 小时与每周额度窗口，上报至 `/api/v1/providers/antigravity/status`。
4. **DeepSeek 余额（可选）**：仅在 `.env` 配置了 `DEEPSEEK_BALANCE_API_KEY` 时，后端通过官方 `GET https://api.deepseek.com/user/balance` 只读查询余额，结果缓存 5 分钟；未配置时返回占位状态。API Key 仅留在后端内存/环境变量中，绝不下发前端或落盘 SQLite。
5. **前端与离线容错**：
   - 前端依据 `resets_at` 在本地每秒计算绝对倒计时；当 `resets_at <= now` 时进入 `awaiting_confirmation`（`00:00:00` + 等待确认），绝不推算下一周期。
   - Service Worker 仅缓存应用外壳，不缓存 `/api/`；业务快照存于 `localStorage`，电脑服务停止时手机 PWA 仍可冷启动并展示缓存状态。

## 3. 状态模型

| 状态 | 产生条件 | 展示行为 |
| --- | --- | --- |
| `unavailable` | 从未成功采集 | 窗口为空，提示尚未同步 |
| `valid` | 最近一次尝试成功，且数据年龄 ≤ `STALE_AFTER_SECONDS`（默认 900s） | 展示最新快照与倒计时 |
| `stale` | 最近一次尝试失败，或数据年龄超过阈值 | 保留上次成功快照，标注数据过期/缓存 |
| `awaiting_confirmation` | 前端计算：窗口 `resets_at <= now` | 显示 `00:00:00` 并提示等待新数据，不推算新周期 |

## 4. 调度与手动刷新

- 采集器采用单线程循环 + 进程级文件锁（`collector.lock`），防止并发重复拉起上游 CLI。
- 正常采集间隔 10 分钟；距 `resets_at ≤ 5 分钟` 时切至 60 秒；失败时执行指数退避（30s → 60s → 120s → 240s → 480s）。
- 点击前端「同步」按钮后，前端调用 `POST /api/v1/refresh`（或 `/api/v1/providers/{id}/refresh`），采集器每 2 秒轮询刷新标记并立即触发一次采集，随后通过 `refresh_handled_at` 回执结束轮询。

## 5. SQLite 表结构

```sql
status_snapshot(
    id=1, payload, updated_at, received_at,
    last_attempt_at, last_error, last_error_at,
    refresh_requested_at, refresh_handled_at, ...
)
provider_snapshots(
    provider PRIMARY KEY, payload, updated_at, received_at,
    last_attempt_at, last_error, last_error_at,
    refresh_requested_at, refresh_handled_at, ...
)
```

- WAL 模式，单写多读。
- 旧上传数据（`updated_at <= 已存储 updated_at`）不会覆盖更新的快照。
- 数据库中不保存任何登录凭据或第三方 API Key。

## 6. 桌面壳与局域网 HTTPS

- Windows 桌面端基于 `pywebview`（Edge WebView2）+ `pystray` 托盘运行，使用 Windows Named Mutex 保证单实例，并管理 FastAPI / Caddy / Collector 的启停生命周期（关闭窗口默认隐藏至托盘，保持后台与手机端可用）。
- FastAPI 始终只绑定 `127.0.0.1:8787`；局域网手机端通过 Caddy（`<LAN-IP>:8443`）的内部 CA HTTPS 反向代理同源访问，防火墙仅放行单个手机 IP 到 `8443`。
