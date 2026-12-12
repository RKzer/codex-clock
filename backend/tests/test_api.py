from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import REPO_ROOT, Settings
from app.main import create_app

UPLOAD_TOKEN = "u" * 32
VIEW_TOKEN = "v" * 32
UPLOAD_HEADERS = {"Authorization": f"Bearer {UPLOAD_TOKEN}"}
VIEW_HEADERS = {"X-View-Token": VIEW_TOKEN}


def iso(delta_seconds: int = 0) -> str:
    value = datetime.now(timezone.utc) + timedelta(seconds=delta_seconds)
    return value.replace(microsecond=0).isoformat().replace("+00:00", "Z")


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    return Settings(
        db_path=tmp_path / "codex_clock.sqlite3",
        pwa_dir=REPO_ROOT / "pwa",
        upload_token=UPLOAD_TOKEN,
        view_token=VIEW_TOKEN,
        stale_after_seconds=900,
    )


@pytest.fixture()
def client(settings: Settings) -> TestClient:
    app = create_app(settings, start_background_workers=False)
    with TestClient(app) as test_client:
        yield test_client


def payload(
    *,
    updated_at: str | None = None,
    status: str = "valid",
    five: dict | None = None,
    weekly: dict | None = None,
    last_error: str | None = None,
    attempt_at: str | None = None,
    refresh_handled_at: str | None = None,
    refresh_request_id: str | None = None,
    collector_started_at: str | None = None,
    codex_started_at: str | None = None,
    codex_finished_at: str | None = None,
) -> dict:
    return {
        "updated_at": updated_at or iso(),
        "source": "codex_app_server",
        "status": status,
        "windows": {
            "five_hour": five
            if five is not None
            else {"used_percent": 35, "resets_at": 1796455592, "window_minutes": 300},
            "weekly": weekly
            if weekly is not None
            else {"used_percent": 60, "resets_at": 1796894920, "window_minutes": 10080},
        },
        "meta": {
            "last_attempt_at": attempt_at or updated_at or iso(),
            "last_error": last_error,
            "codex_cli_version": "codex-cli 0.166.0-alpha.5.1",
            "codex_source": "desktop_bundle",
            "refresh_handled_at": refresh_handled_at,
            "refresh_request_id": refresh_request_id,
            "collector_started_at": collector_started_at,
            "codex_started_at": codex_started_at,
            "codex_finished_at": codex_finished_at,
        },
    }


def test_health_needs_no_token(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["database"] == "ok"


def test_status_requires_view_token(client: TestClient) -> None:
    assert client.get("/api/v1/status").status_code == 401
    assert client.get("/api/v1/status", headers={"X-View-Token": "wrong"}).status_code == 401
    assert client.get("/api/v1/status", headers=VIEW_HEADERS).status_code == 200


def test_upload_requires_upload_token(client: TestClient) -> None:
    assert client.post("/api/v1/status", json=payload()).status_code == 401
    assert (
        client.post("/api/v1/status", json=payload(), headers={"Authorization": "Bearer nope"}).status_code
        == 401
    )


def test_upload_then_read(client: TestClient) -> None:
    response = client.post("/api/v1/status", json=payload(), headers=UPLOAD_HEADERS)
    assert response.status_code == 200
    assert response.json()["accepted"] is True

    body = client.get("/api/v1/status", headers=VIEW_HEADERS).json()
    assert body["status"] == "valid"
    assert body["source"] == "codex_app_server"
    assert body["windows"]["five_hour"] == {
        "used_percent": 35,
        "resets_at": 1796455592,
        "window_minutes": 300,
    }
    assert body["meta"]["last_success_at"] == body["updated_at"]
    assert body["meta"]["last_error"] is None


def test_older_upload_does_not_overwrite_newer(client: TestClient) -> None:
    newer = payload(updated_at=iso(0), five={"used_percent": 10, "resets_at": 1796455592, "window_minutes": 300})
    older = payload(updated_at=iso(-600), five={"used_percent": 90, "resets_at": 1796455592, "window_minutes": 300})
    assert client.post("/api/v1/status", json=newer, headers=UPLOAD_HEADERS).json()["accepted"] is True

    result = client.post("/api/v1/status", json=older, headers=UPLOAD_HEADERS).json()
    assert result["accepted"] is False
    assert result["reason"] == "older_or_equal"

    body = client.get("/api/v1/status", headers=VIEW_HEADERS).json()
    assert body["windows"]["five_hour"]["used_percent"] == 10


def test_failed_attempt_marks_stale_and_keeps_data(client: TestClient) -> None:
    good = payload(five={"used_percent": 20, "resets_at": 1796455592, "window_minutes": 300})
    client.post("/api/v1/status", json=good, headers=UPLOAD_HEADERS)

    failure = payload(
        updated_at=good["updated_at"],
        status="stale",
        five=good["windows"]["five_hour"],
        weekly=good["windows"]["weekly"],
        last_error="app_server: boom",
    )
    result = client.post("/api/v1/status", json=failure, headers=UPLOAD_HEADERS).json()
    assert result["accepted"] is False

    body = client.get("/api/v1/status", headers=VIEW_HEADERS).json()
    assert body["status"] == "stale"
    assert body["windows"]["five_hour"]["used_percent"] == 20
    assert "boom" in body["meta"]["last_error"]


def test_old_success_becomes_stale_by_age(client: TestClient) -> None:
    old = payload(updated_at=iso(-3600))
    assert client.post("/api/v1/status", json=old, headers=UPLOAD_HEADERS).json()["accepted"] is True
    body = client.get("/api/v1/status", headers=VIEW_HEADERS).json()
    assert body["status"] == "stale"


def test_unavailable_before_first_success(client: TestClient) -> None:
    body = client.get("/api/v1/status", headers=VIEW_HEADERS).json()
    assert body["status"] == "unavailable"
    assert body["windows"] == {"five_hour": None, "weekly": None}
    assert body["updated_at"] is None


def test_missing_window_stays_null(client: TestClient) -> None:
    item = payload(weekly=None)
    item["windows"]["weekly"] = None
    assert client.post("/api/v1/status", json=item, headers=UPLOAD_HEADERS).json()["accepted"] is True
    body = client.get("/api/v1/status", headers=VIEW_HEADERS).json()
    assert body["windows"]["weekly"] is None
    assert body["windows"]["five_hour"]["used_percent"] == 35


def test_both_windows_missing_is_rejected(client: TestClient) -> None:
    item = payload()
    item["windows"] = {"five_hour": None, "weekly": None}
    response = client.post("/api/v1/status", json=item, headers=UPLOAD_HEADERS)
    assert response.status_code == 422


def test_refresh_flag_round_trip(client: TestClient) -> None:
    first = client.post("/api/v1/refresh", headers=VIEW_HEADERS)
    assert first.status_code == 200
    requested_at = first.json()["requested_at"]
    assert requested_at

    state = client.get("/api/v1/refresh", headers=UPLOAD_HEADERS).json()
    assert state["pending"] is True

    client.post(
        "/api/v1/status",
        json=payload(refresh_handled_at=requested_at),
        headers=UPLOAD_HEADERS,
    )
    state = client.get("/api/v1/refresh", headers=UPLOAD_HEADERS).json()
    assert state["pending"] is False
    assert state["handled_at"] == requested_at

    body = client.get("/api/v1/status", headers=VIEW_HEADERS).json()
    assert body["meta"]["refresh_handled_at"] == requested_at


def test_refresh_is_throttled(client: TestClient) -> None:
    client.post("/api/v1/refresh", headers=VIEW_HEADERS)
    second = client.post("/api/v1/refresh", headers=VIEW_HEADERS).json()
    assert second["throttled"] is True


def test_pwa_is_served_same_origin(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "Codex Clock" in response.text
    manifest = client.get("/manifest.webmanifest")
    assert manifest.status_code == 200
    assert manifest.json()["start_url"] == "/"


def test_refresh_request_id_and_timing_round_trip(client: TestClient) -> None:
    response = client.post(
        "/api/v1/refresh",
        headers=VIEW_HEADERS,
        json={"request_id": "req-test-1", "client_t0": iso(), "client_t1": iso()},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["request_id"] == "req-test-1"
    assert body["accepted"] is True
    requested_at = body["requested_at"]
    assert requested_at

    state = client.get("/api/v1/refresh", headers=UPLOAD_HEADERS).json()
    assert state["request_id"] == "req-test-1"
    assert state["pending"] is True

    client.post(
        "/api/v1/status",
        headers=UPLOAD_HEADERS,
        json=payload(
            refresh_handled_at=requested_at,
            refresh_request_id="req-test-1",
            collector_started_at=requested_at,
            codex_started_at=requested_at,
            codex_finished_at=requested_at,
        ),
    )
    status = client.get("/api/v1/status", headers=VIEW_HEADERS).json()
    meta = status["meta"]
    assert meta["refresh_request_id"] == "req-test-1"
    assert meta["refresh_handled_at"] == requested_at
    assert meta["refresh_collector_started_at"] == requested_at
    assert meta["refresh_codex_started_at"] == requested_at
    assert meta["refresh_codex_finished_at"] == requested_at
    assert meta["refresh_sqlite_committed_at"]
    assert meta["collector_seen_at"]
    assert meta["collector_online"] is True


def test_old_refresh_result_cannot_overwrite_new_request(client: TestClient) -> None:
    first = client.post(
        "/api/v1/refresh", headers=VIEW_HEADERS, json={"request_id": "old-request"}
    ).json()
    db = client.app.state.db
    db.request_refresh(iso(), "new-request", iso())
    result = client.post(
        "/api/v1/status",
        headers=UPLOAD_HEADERS,
        json=payload(refresh_handled_at=first["requested_at"], refresh_request_id="old-request"),
    ).json()
    assert result["accepted"] is False
    assert result["reason"] == "stale_refresh_request"
    status = client.get("/api/v1/status", headers=VIEW_HEADERS).json()
    assert status["meta"]["refresh_request_id"] == "new-request"


def test_providers_catalog_and_antigravity_round_trip(client: TestClient) -> None:
    initial = client.get("/api/v1/providers", headers=VIEW_HEADERS)
    assert initial.status_code == 200
    providers = initial.json()["providers"]
    assert set(providers.keys()) == {"antigravity", "deepseek"}
    assert providers["antigravity"]["supported"] is True
    assert providers["antigravity"]["status"] == "unavailable"
    assert providers["deepseek"]["supported"] is False
    assert providers["deepseek"]["kind"] == "balance"

    ag_payload = payload(
        five={"used_percent": 25, "resets_at": 1796455592, "window_minutes": 300},
        weekly={"used_percent": 10, "resets_at": 1796894920, "window_minutes": 10080},
    )
    ag_payload["source"] = "antigravity_cli"
    upload = client.post("/api/v1/providers/antigravity/status", json=ag_payload, headers=UPLOAD_HEADERS)
    assert upload.status_code == 200
    assert upload.json()["accepted"] is True

    ag_status = client.get("/api/v1/providers/antigravity/status", headers=VIEW_HEADERS).json()
    assert ag_status["status"] == "valid"
    assert ag_status["source"] == "antigravity_cli"
    assert ag_status["windows"]["five_hour"]["used_percent"] == 25

    assert client.get("/api/v1/providers/unknown/status", headers=VIEW_HEADERS).status_code == 404


def test_provider_refresh_round_trip(client: TestClient) -> None:
    ds_refresh = client.post("/api/v1/providers/deepseek/refresh", headers=VIEW_HEADERS)
    assert ds_refresh.status_code == 200
    assert ds_refresh.json()["accepted"] is False

    req = client.post(
        "/api/v1/providers/antigravity/refresh",
        headers=VIEW_HEADERS,
        json={"request_id": "ag-req-1"},
    )
    assert req.status_code == 200
    assert req.json()["accepted"] is True
    requested_at = req.json()["requested_at"]

    pending = client.get("/api/v1/providers/refresh", headers=UPLOAD_HEADERS).json()
    assert pending["providers"]["antigravity"]["pending"] is True
    assert pending["providers"]["antigravity"]["request_id"] == "ag-req-1"

    ag_payload = payload(refresh_handled_at=requested_at, refresh_request_id="ag-req-1")
    ag_payload["source"] = "antigravity_cli"
    client.post("/api/v1/providers/antigravity/status", json=ag_payload, headers=UPLOAD_HEADERS)

    done = client.get("/api/v1/providers/refresh", headers=UPLOAD_HEADERS).json()
    assert done["providers"]["antigravity"]["pending"] is False


def test_pwa_shell_assets_are_versioned_and_revalidated(client: TestClient) -> None:
    index_res = client.get("/")
    assert index_res.status_code == 200
    assert index_res.headers.get("cache-control") == "no-cache"
    assert "/styles.css?v=18" in index_res.text
    assert "/i18n.js?v=18" in index_res.text
    assert "/app.js?v=18" in index_res.text

    sw_res = client.get("/sw.js")
    assert sw_res.status_code == 200
    assert sw_res.headers.get("cache-control") == "no-cache"
    assert '"/styles.css?v=18"' in sw_res.text
    assert '"/i18n.js?v=18"' in sw_res.text
    assert '"/app.js?v=18"' in sw_res.text

    js_res = client.get("/app.js?v=18")
    assert js_res.status_code == 200
    assert js_res.headers.get("cache-control") == "no-cache"

    i18n_res = client.get("/i18n.js?v=18")
    assert i18n_res.status_code == 200
    assert i18n_res.headers.get("cache-control") == "no-cache"


def test_deepseek_balance_adapter_and_key_isolation(settings: Settings) -> None:
    secret_key = "sk-deepseek-test-secret-do-not-leak"
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        assert request.headers.get("Authorization") == f"Bearer {secret_key}"
        return httpx.Response(
            200,
            json={
                "is_available": True,
                "balance_infos": [
                    {
                        "currency": "CNY",
                        "total_balance": "110.00",
                        "granted_balance": "10.00",
                        "topped_up_balance": "100.00",
                    }
                ],
            },
        )

    ds_settings = replace(settings, deepseek_balance_api_key=secret_key)
    app = create_app(
        ds_settings,
        start_background_workers=False,
        deepseek_transport=httpx.MockTransport(handler),
    )
    with TestClient(app) as ds_client:
        refresh = ds_client.post("/api/v1/providers/deepseek/refresh", headers=VIEW_HEADERS)
        assert refresh.status_code == 200
        assert refresh.json()["accepted"] is True
        assert calls["count"] == 1

        status_res = ds_client.get("/api/v1/providers/deepseek/status", headers=VIEW_HEADERS)
        assert status_res.status_code == 200
        body = status_res.json()
        assert body["supported"] is True
        assert body["status"] == "valid"
        assert body["balance"]["configured"] is True
        assert body["balance"]["is_available"] is True
        assert body["balance"]["currency"] == "CNY"
        assert body["balance"]["total_balance"] == "110.00"
        assert body["balance"]["granted_balance"] == "10.00"
        assert body["balance"]["topped_up_balance"] == "100.00"
        assert secret_key not in json.dumps(body)

        # Second refresh within 30s uses backend cache rather than hitting upstream again.
        cached_refresh = ds_client.post("/api/v1/providers/deepseek/refresh", headers=VIEW_HEADERS)
        assert cached_refresh.json()["throttled"] is True
        assert calls["count"] == 1

        row = app.state.db.get_provider_status("deepseek")
        assert secret_key not in json.dumps(row)


def test_public_ca_route_serves_only_public_certificate(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.main as main_mod

    monkeypatch.setattr(main_mod, "REPO_ROOT", tmp_path)
    assert client.get("/ca.crt").status_code == 404

    cert_dir = tmp_path / "certs"
    cert_dir.mkdir(parents=True, exist_ok=True)
    cert_file = cert_dir / "CodexClock-LAN-RootCA.crt"
    cert_file.write_text("-----BEGIN PRIVATE KEY-----\nSECRET\n-----END PRIVATE KEY-----\n", encoding="utf-8")
    assert client.get("/ca.crt").status_code == 500

    cert_file.write_text("-----BEGIN CERTIFICATE-----\nPUBLIC\n-----END CERTIFICATE-----\n", encoding="utf-8")
    res = client.get("/ca.crt")
    assert res.status_code == 200
    assert res.headers["content-type"] == "application/x-x509-ca-cert"
    assert "CodexClock-LAN-RootCA.crt" in res.headers["content-disposition"]
    assert "-----BEGIN CERTIFICATE-----" in res.text
