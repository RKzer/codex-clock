# verification —— 第一阶段技术验证模块

本目录只做**可行性验证**，不是产品采集器。产品实现见第二阶段（`collector/`）。

## 内容

| 文件 | 作用 |
| --- | --- |
| `probe_app_server.py` | 启动本机 `codex app-server`（stdio），完成握手并调用 `account/read`、`account/rateLimits/read`，输出脱敏报告 |
| `artifacts/probe_report_real.json` | 真实账号读取结果（已移除 `accountId`、重置券 ID） |
| `artifacts/probe_report_logged_out.json` | 未登录分支结果 |
| `artifacts/probe_report_timeout.json` | 超时分支结果 |
| `artifacts/probe_report_notfound.json` | 找不到 CLI 分支结果 |
| `artifacts/empty_codex_home/` | 负向测试用隔离 `CODEX_HOME`，首次运行前需创建 |

## 前置条件

1. Windows，已安装 Codex 桌面端或官方 CLI；
2. 已在本机登录（`codex login status` 显示 `Logged in using ChatGPT`）；
3. Python 3.11+。

## 运行

```powershell
# 真实账号读取（会启动 app-server，需要可写 %USERPROFILE%\.codex）
python verification\probe_app_server.py --label real --timeout 30

# 未登录分支：使用空的隔离 CODEX_HOME，不影响真实登录
New-Item -ItemType Directory -Force verification\artifacts\empty_codex_home | Out-Null
python verification\probe_app_server.py --label logged_out `
  --codex-home verification\artifacts\empty_codex_home --timeout 20

# 超时分支
python verification\probe_app_server.py --label timeout `
  --codex-home verification\artifacts\empty_codex_home --timeout 0.01

# 找不到 CLI 分支
python verification\probe_app_server.py --label notfound --codex "Z:\no\such\codex.exe"
```

退出码：`0` 表示读取并解析成功，`1` 表示失败（`artifacts/probe_report_<label>.json` 中有 `stage` 与 `errors`）。

## 输出判读

```jsonc
{
  "ok": true,
  "stage": "done",
  "five_hour_rendered": { "used_percent": 100, "window_minutes": 300, "resets_at_local": "..." },
  "weekly_rendered":    { "used_percent": 46,  "window_minutes": 10080, "resets_at_local": "..." },
  "shutdown": { "graceful": true, "exit_code": 0 }
}
```

- `stage` 指出失败发生在哪一步：`discover` / `start` / `initialize` / `account_read` / `rate_limits_read` / `parse`；
- `errors[].type` 取值：`rpc` / `timeout` / `not_found` / `not_logged_in` / `shutdown`；
- `rate_limits` 为脱敏后的原始响应，便于核对字段。

## 安全边界

- 不读取、不打印、不保存 `auth.json` 或 Token；
- `account/read` 的 `email`、`chatgptAccountId` 不写入报告；
- 只调用只读接口，不调用任何重置/消费接口；
- 真实测试需要 app-server 写入 `%USERPROFILE%\.codex`，在受限沙箱中会失败并给出 sqlite 错误。

## 测试结论

见 `docs/phase1-verification-report.md`。
