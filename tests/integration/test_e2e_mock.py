from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "collector"))

from app.config import REPO_ROOT, Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from codex_clock_collector.collection import Collector  # noqa: E402
from codex_clock_collector.config import CollectorConfig  # noqa: E402
from codex_clock_collector.state import StateStore  # noqa: E402
from codex_clock_collector.uploader import BackendClient  # noqa: E402

FAKE_APP_SERVER = REPO_ROOT / "collector" / "tests" / "fixtures" / "fake_app_server.py"
UPLOAD_TOKEN = "u" * 32
VIEW_TOKEN = "v" * 32


@pytest.fixture()
def live_server(tmp_path: Path):
    settings = Settings(
        db_path=tmp_path / "e2e.sqlite3",
        pwa_dir=REPO_ROOT / "pwa",
        upload_token=UPLOAD_TOKEN,
        view_token=VIEW_TOKEN,
        stale_after_seconds=900,
    )
    app = create_app(settings, start_background_workers=False)
    config = uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    assert server.started, "uvicorn did not start"
    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}", settings
    server.should_exit = True
    thread.join(timeout=10)


def test_mock_collector_to_backend_to_reader(live_server) -> None:
    base_url, settings = live_server
    state_dir = settings.db_path.parent / "collector-state"

    collector_config = CollectorConfig(
        server_url=base_url,
        upload_token=UPLOAD_TOKEN,
        codex_path=None,
        state_dir=state_dir,
        interval_seconds=600,
        near_reset_seconds=300,
        near_reset_interval_seconds=60,
        refresh_poll_seconds=30,
        app_server_timeout=30.0,
        http_timeout=10.0,
        log_level="INFO",
    )
    collector = Collector(
        collector_config,
        BackendClient(base_url, UPLOAD_TOKEN, timeout=10.0),
        StateStore(state_dir),
        command_override=[sys.executable, str(FAKE_APP_SERVER)],
    )
    outcome = collector.collect()
    assert outcome.upload["accepted"] is True

    headers = {"X-View-Token": VIEW_TOKEN}
    with httpx.Client(base_url=base_url, timeout=10, trust_env=False) as client:
        body = client.get("/api/v1/status", headers=headers).json()
        assert body["status"] == "valid"
        assert body["windows"]["five_hour"]["used_percent"] == 35
        assert body["windows"]["weekly"]["used_percent"] == 60
        assert body["meta"]["last_error"] is None

        # Remote refresh flag is visible to the collector.
        assert client.get("/api/v1/refresh", headers={"Authorization": f"Bearer {UPLOAD_TOKEN}"}).json()["pending"] is False
        assert client.post("/api/v1/refresh", headers=headers).json()["requested_at"]
        assert client.get("/api/v1/refresh", headers={"Authorization": f"Bearer {UPLOAD_TOKEN}"}).json()["pending"] is True

    # Persistence: a fresh app instance on the same SQLite file still serves the data.
    second = create_app(settings, start_background_workers=False)
    with TestClient(second) as client:
        body = client.get("/api/v1/status", headers=headers).json()
        assert body["status"] == "valid"
        assert body["windows"]["five_hour"]["used_percent"] == 35
