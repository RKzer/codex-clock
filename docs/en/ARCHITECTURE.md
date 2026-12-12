# Architecture & Data Flow

## 1. Component Overview

```mermaid
flowchart LR
    subgraph Windows["Windows Host"]
        CLI["Codex CLI / Store App<br/>codex.exe"]
        AGY["Antigravity CLI<br/>agy.exe"]
        COL["Collector<br/>discovery / app_server / antigravity<br/>ratelimits / scheduler / uploader"]
        CLI -->|"app-server stdio JSON-RPC"| COL
        AGY -->|"agy usage --output-format json"| COL
    end

    subgraph Server["Local Backend (127.0.0.1:8787)"]
        API["FastAPI<br/>/api/v1/* + Static PWA"]
        DS["DeepSeek Balance Adapter<br/>optional, backend-only 5m cache"]
        DB[("SQLite WAL<br/>status_snapshot<br/>provider_snapshots")]
        API --> DB
        DS --> DB
    end

    COL -->|"POST /api/v1/status & providers<br/>UPLOAD_TOKEN"| API
    API --> DESKTOP["Windows Desktop Shell<br/>pywebview + System Tray"]
    API --> CADDY["Caddy LAN HTTPS<br/>&lt;LAN-IP&gt;:8443"]
    CADDY -->|"GET / POST refresh<br/>VIEW_TOKEN"| PWA["Mobile PWA / Web UI<br/>Local / More AI / Settings<br/>Service Worker + localStorage"]
```

## 2. Data Flow

1. **Codex Collection**: Discovers `codex.exe` (`CODEX_CLOCK_CODEX_PATH` → `PATH` → newest Microsoft Store `OpenAI.Codex` package → bundled `.codex/.sandbox-bin/codex.exe`), starts a short-lived `codex app-server`, runs read-only `account/read` and `account/rateLimits/read`, and extracts 5-hour (300m) and weekly (10080m) windows.
2. **Rolling Full-Quota Normalization**: When 100% available, Codex may return a rolling placeholder `resetsAt ≈ now + windowDuration`. `normalize_rolling_full_resets()` normalizes that to `resets_at = null` so the UI hides the countdown instead of displaying a fake 5-hour timer.
3. **Antigravity Collection**: When `agy.exe` is present (`PATH` or `%LOCALAPPDATA%\agy\bin\agy.exe`), runs `agy usage --output-format json`, aggregates 5-hour and weekly buckets, and uploads to `/api/v1/providers/antigravity/status`.
4. **DeepSeek Balance (Optional)**: Only active when `DEEPSEEK_BALANCE_API_KEY` is configured in `.env`; queries `GET https://api.deepseek.com/user/balance` from the backend with a 5-minute cache. The API key never leaves the backend.
5. **Frontend & Offline Resilience**:
   - Countdowns compute locally every second from absolute `resets_at`; once `resets_at <= now`, the window enters `awaiting_confirmation` (`00:00:00`) without fabricating a next cycle.
   - Multi-language UI (`pwa/i18n.js`) supports `zh-CN`, `zh-TW`, `en`, and `ja` client-side with zero external dependencies.
   - Service Worker caches only the static shell (never `/api/`); snapshots persist in `localStorage` for offline mobile cold starts.

## 3. SQLite Schema

- `status_snapshot`: single-row latest Codex snapshot + refresh handshake metadata.
- `provider_snapshots`: one row per extra provider (`antigravity`, `deepseek`) + refresh metadata.
- WAL mode; older uploads (`updated_at <= stored`) never overwrite newer snapshots; zero credentials stored.
