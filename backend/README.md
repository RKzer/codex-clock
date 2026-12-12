# Backend

FastAPI + SQLite 后端服务，同源托管 Web / PWA 前端。

## 本地运行

```powershell
python -m venv .venv
.venv\Scripts\pip install -r backend\requirements.txt
$env:PYTHONPATH = "backend"
.venv\Scripts\python -m uvicorn app.main:create_default_app --factory --host 127.0.0.1 --port 8787
```

也可直接通过根目录 `Setup Codex Clock.cmd` 或 `scripts\run_local.ps1` 自动初始化环境与 `.env`。

必填环境变量：`UPLOAD_TOKEN`、`VIEW_TOKEN`（均 ≥16 字符且必须不同）。完整配置见仓库根 `.env.example`。

## API 列表

| 方法 | 路径 | 鉴权 | 说明 |
| --- | --- | --- | --- |
| GET | `/api/v1/health` | 无 | 健康检查 |
| GET | `/ca.crt` | 无 | 下载局域网公钥根证书（仅提供已导出的公钥） |
| POST | `/api/v1/status` | `Authorization: Bearer <UPLOAD_TOKEN>` | 接收 Codex 采集结果 / 失败上报 |
| GET | `/api/v1/status` | `X-View-Token: <VIEW_TOKEN>` | 读取 Codex 最新额度快照 |
| POST | `/api/v1/refresh` | `X-View-Token` | 前端请求一次 Codex 实时刷新 |
| GET | `/api/v1/refresh` | `Authorization: Bearer <UPLOAD_TOKEN>` | Collector 轮询 Codex 刷新标记 |
| GET | `/api/v1/providers` | `X-View-Token` | 读取全部扩展 AI（Antigravity / DeepSeek）状态 |
| GET | `/api/v1/providers/{id}/status` | `X-View-Token` | 读取指定扩展 AI 状态 |
| POST | `/api/v1/providers/{id}/status` | `Authorization: Bearer <UPLOAD_TOKEN>` | 上传扩展 AI 快照（如 Antigravity） |
| POST | `/api/v1/providers/{id}/refresh` | `X-View-Token` | 触发指定扩展 AI 刷新 |
| GET | `/api/v1/providers/refresh` | `Authorization: Bearer <UPLOAD_TOKEN>` | Collector 轮询扩展 AI 刷新标记 |

`POST /api/v1/status` 语义：
- `status=valid`：仅当 `updated_at` 晚于已存储快照时覆盖；
- `status=stale|unavailable`：仅更新 `last_attempt_at / last_error`，保留上一次成功快照。

## 设计要点

- SQLite（WAL 模式）保存最新快照：`status_snapshot` 与 `provider_snapshots`，不存储任何历史或账号凭据。
- 对外状态由后端计算：`unavailable / valid / stale`；`awaiting_confirmation` 由前端依据 `resets_at <= now` 判定。
- DeepSeek 余额适配器仅在 `.env` 配置了 `DEEPSEEK_BALANCE_API_KEY` 时运行，通过官方 `GET https://api.deepseek.com/user/balance` 只读查询，默认 5 分钟缓存；API Key 永不写入 SQLite、日志或前端响应。
- 令牌比较使用 `secrets.compare_digest`；API 响应头强制 `Cache-Control: no-store`。
- 日志不记录 `Authorization` 或 `X-View-Token` 请求头。

## 测试

```powershell
$env:PYTHONPATH = "backend"
python -m pytest backend\tests -q
```

## Docker（可选）

```bash
docker build -f backend/Dockerfile -t codex-clock .
docker run --rm -p 127.0.0.1:8787:8000 --env-file .env -v "$PWD/data:/data" codex-clock
```

或 `docker compose up -d --build`。
