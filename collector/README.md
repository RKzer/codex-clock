# Windows Collector

纯标准库 Python（3.11+），无第三方依赖。通过官方 Codex App Server 的
`account/rateLimits/read` 读取额度并上传。

## 运行

```powershell
# 从仓库根目录
$env:PYTHONPATH = "collector"
python -m codex_clock_collector once      # 采集并上传一次（手动同步）
python -m codex_clock_collector run       # 常驻调度
python -m codex_clock_collector status    # 查看本地 state.json
python -m codex_clock_collector doctor    # 诊断 CLI / 登录 / 后端
python -m codex_clock_collector install-autostart
python -m codex_clock_collector uninstall-autostart
```

也可用 `scripts\run_collector.ps1 -Command once`。

## 配置

读取仓库根目录 `.env`（不覆盖已存在的环境变量），关键项：

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `CODEX_CLOCK_SERVER` | 无（必填） | 后端地址 |
| `UPLOAD_TOKEN` | 无（必填） | 上传令牌，仅用于 `Authorization: Bearer` |
| `CODEX_CLOCK_CODEX_PATH` | 空 | 显式 CLI 路径，优先级最高；写错不会回退 |
| `CODEX_CLOCK_STATE_DIR` | `%LOCALAPPDATA%\CodexClock` | 状态与日志目录 |
| `CODEX_CLOCK_INTERVAL_SECONDS` | 600 | 正常采集间隔 |
| `CODEX_CLOCK_NEAR_RESET_SECONDS` | 300 | 距重置多久进入一分钟轮询 |
| `CODEX_CLOCK_NEAR_RESET_INTERVAL_SECONDS` | 60 | 临近/等待确认时的间隔 |
| `CODEX_CLOCK_REFRESH_POLL_SECONDS` | 2 | 手机刷新标记轮询 |
| `CODEX_CLOCK_APP_SERVER_TIMEOUT` | 30 | 单次 RPC 超时 |
| `CODEX_CLOCK_HTTP_TIMEOUT` | 15 | 上传超时 |
| `CODEX_CLOCK_LOG_LEVEL` | INFO | 日志级别 |

## CLI 探测优先级

1. `CODEX_CLOCK_CODEX_PATH`（显式指定，不存在直接报错）；
2. `PATH` 中的 `codex`（npm 的 `.cmd` shim 会自动经 `cmd.exe /c` 调用）；
3. `%USERPROFILE%\.codex\.sandbox-bin\codex.exe`（桌面端捆绑，记录
   `codex_source=desktop_bundle` 与版本，不视为稳定公开接口）；
4. 都没有：退出码 3，输出官方安装指引，不伪造数据。

## 调度规则

- 启动立即采集；正常每 10 分钟。
- 距 `resets_at` ≤ 5 分钟：每 60 秒。
- `resets_at` 已过但仍无新状态：每 60 秒重试，直到拿到新的 `resets_at`；
  不推算下一轮时间。
- 失败：30/60/120/240/480 秒退避，之后回到 10 分钟；单线程 + 文件锁，
  不会并发。
- 手机刷新标记：每 2 秒查询，发现新请求立即采集，成功后回传
  `refresh_handled_at`。
- 调度循环 tick 1 秒；只有刷新请求会触发额外采集，正常采集仍按 600 秒/临近 60 秒规则。

## 退出码

| 码 | 含义 |
| --- | --- |
| 0 | 成功 |
| 1 | 未分类异常 |
| 2 | 配置错误 |
| 3 | 找不到 Codex CLI |
| 4 | app-server / RPC 错误 |
| 5 | 未登录 |
| 6 | 额度解析错误（含异常时间单位） |
| 7 | 上传失败 |
| 8 | 已有采集器实例在运行 |

## 日志

`%LOCALAPPDATA%\CodexClock\collector.log`（或 `CODEX_CLOCK_STATE_DIR`），
按 1MB × 3 滚动。日志包含阶段、CLI 来源、版本、解析结果、上传结果与错误，
**不包含任何令牌**。

## 测试

```powershell
$env:PYTHONPATH = "collector"
python -m pytest collector\tests -q
```

包含：窗口按 duration 识别、非 codex 桶拒绝、毫秒时间戳报错、缺失周期、
重复窗口、调度延迟、失败退避、CLI 优先级、文件锁、假 app-server 进程级采集。

## 已知问题

- 受限沙箱（禁止写 `%USERPROFILE%\.codex`）下 app-server 会退出并报
  `failed to initialize sqlite state runtime`；正常桌面会话不受影响。
- 桌面端捆绑 CLI 路径与版本由桌面端管理，升级后可能变化；产品会记录来源与
  版本，并在失败时给出安装指引。
