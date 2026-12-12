"""HTTP API for Codex Clock."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status

from .models import (
    HealthResponse,
    ProviderRefreshItem,
    ProvidersRefreshResponse,
    ProvidersResponse,
    ProviderStatusEntry,
    RefreshRequest,
    RefreshRequestResult,
    RefreshState,
    StatusPayload,
    StatusResponse,
    UploadResult,
    Windows,
)
from .security import require_upload_token, require_view_token
from .timeutil import now_iso, now_iso_ms, parse_iso

logger = logging.getLogger("codex_clock.api")
router = APIRouter()

VERSION = "0.4.0"
REFRESH_THROTTLE_SECONDS = 10
COLLECTOR_ONLINE_SECONDS = 15
EMPTY_WINDOWS = {"five_hour": None, "weekly": None}

PROVIDER_CATALOG: dict[str, dict[str, object]] = {
    "antigravity": {
        "name": "Antigravity",
        "kind": "quota",
        "supported": True,
    },
    "deepseek": {
        "name": "DeepSeek",
        "kind": "balance",
        "supported": False,
    },
}


def _require_provider(provider_id: str) -> dict[str, object]:
    spec = PROVIDER_CATALOG.get(provider_id)
    if spec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"unknown provider: {provider_id}",
        )
    return spec


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _at_least_as_new(a: str | None, b: str | None) -> bool:
    if not a or not b:
        return bool(a)
    return parse_iso(a) >= parse_iso(b)


def _collector_online(row: dict, now: datetime) -> bool:
    seen = row.get("collector_seen_at")
    if not seen:
        return False
    try:
        return (now - parse_iso(seen)).total_seconds() <= COLLECTOR_ONLINE_SECONDS
    except ValueError:
        return False


def _build_status_fields(
    row: dict,
    settings,
    *,
    collector_online: bool,
    collector_seen_at: str | None,
    now: datetime | None = None,
) -> dict:
    payload = row.get("payload") or {}
    last_success = row.get("updated_at")
    last_attempt = row.get("last_attempt_at")
    last_error = row.get("last_error")

    if not payload or not last_success:
        computed = "unavailable"
        windows = EMPTY_WINDOWS
        source = None
        updated_at = None
    else:
        computed = "valid"
        if last_error and _at_least_as_new(row.get("last_error_at"), last_success):
            computed = "stale"
        else:
            current = now or _utc_now()
            try:
                age = (current - parse_iso(last_success)).total_seconds()
            except ValueError:
                age = None
            if age is None or age > settings.stale_after_seconds:
                computed = "stale"
        windows = payload.get("windows") or EMPTY_WINDOWS
        source = payload.get("source")
        updated_at = last_success

    return {
        "updated_at": updated_at,
        "source": source,
        "status": computed,
        "windows": Windows(**windows),
        "meta": {
            "last_attempt_at": last_attempt,
            "last_success_at": last_success,
            "last_error": last_error,
            "server_time": now_iso(),
            "stale_after_seconds": settings.stale_after_seconds,
            "refresh_requested_at": row.get("refresh_requested_at"),
            "refresh_handled_at": row.get("refresh_handled_at"),
            "refresh_request_id": row.get("refresh_request_id"),
            "refresh_received_at": row.get("refresh_received_at"),
            "refresh_collector_started_at": row.get("refresh_collector_started_at"),
            "refresh_codex_started_at": row.get("refresh_codex_started_at"),
            "refresh_codex_finished_at": row.get("refresh_codex_finished_at"),
            "refresh_sqlite_committed_at": row.get("refresh_sqlite_committed_at"),
            "collector_seen_at": collector_seen_at,
            "collector_online": collector_online,
        },
    }


def _status_response(request: Request, now: datetime | None = None) -> StatusResponse:
    db = request.app.state.db
    settings = request.app.state.settings
    row = db.get_status() or {}
    current = now or _utc_now()
    fields = _build_status_fields(
        row,
        settings,
        collector_online=_collector_online(row, current),
        collector_seen_at=row.get("collector_seen_at"),
        now=current,
    )
    return StatusResponse(**fields)


def _upload_snapshot(
    request: Request,
    payload: StatusPayload,
    *,
    provider_id: str | None = None,
) -> UploadResult:
    db = request.app.state.db
    receive_time = now_iso()
    meta = payload.meta
    attempt_at = (meta.last_attempt_at if meta else None) or receive_time
    error = meta.last_error if meta else None
    if error is not None:
        error = str(error)[:500]
    if payload.status != "valid" and not error:
        error = f"collector reported status={payload.status}"

    db.record_snapshot_attempt(attempt_at, error, provider_id=provider_id)

    stored_before = db.get_snapshot(provider_id) or {}
    current_request_id = stored_before.get("refresh_request_id")
    if meta and meta.refresh_request_id and current_request_id and meta.refresh_request_id != current_request_id:
        logger.info(
            "ignored stale refresh result provider=%s request_id=%s current=%s",
            provider_id or "codex",
            meta.refresh_request_id,
            current_request_id,
        )
        return UploadResult(
            accepted=False,
            reason="stale_refresh_request",
            last_success_at=stored_before.get("updated_at"),
        )

    if meta:
        db.mark_snapshot_refresh_handled(
            meta.refresh_handled_at or receive_time,
            request_id=meta.refresh_request_id,
            collector_started_at=meta.collector_started_at,
            codex_started_at=meta.codex_started_at,
            codex_finished_at=meta.codex_finished_at,
            committed_at=now_iso_ms(),
            provider_id=provider_id,
        )

    if payload.status != "valid":
        logger.info(
            "attempt recorded provider=%s status=%s error=%s",
            provider_id or "codex",
            payload.status,
            bool(error),
        )
        return UploadResult(
            accepted=False,
            reason=f"reported_status_{payload.status}",
            last_success_at=(db.get_snapshot(provider_id) or {}).get("updated_at"),
        )

    if payload.windows.five_hour is None and payload.windows.weekly is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="at least one quota window is required",
        )

    stored = db.get_snapshot(provider_id) or {}
    stored_updated = stored.get("updated_at")
    if stored_updated and parse_iso(payload.updated_at) <= parse_iso(stored_updated):
        logger.info(
            "ignored older upload provider=%s updated_at=%s stored=%s",
            provider_id or "codex",
            payload.updated_at,
            stored_updated,
        )
        return UploadResult(
            accepted=False,
            reason="older_or_equal",
            last_success_at=stored_updated,
        )

    stored_payload = payload.model_dump()
    db.save_snapshot(stored_payload, payload.updated_at, receive_time, provider_id=provider_id)
    logger.info("stored snapshot provider=%s updated_at=%s", provider_id or "codex", payload.updated_at)
    return UploadResult(accepted=True, reason=None, last_success_at=payload.updated_at)


def _request_snapshot_refresh(
    request: Request,
    body: RefreshRequest | None,
    *,
    provider_id: str | None = None,
) -> RefreshRequestResult:
    db = request.app.state.db
    codex_row = db.get_status() or {}
    row = codex_row if provider_id is None else (db.get_snapshot(provider_id) or {})
    previous = row.get("refresh_requested_at")
    now = _utc_now()
    previous_id = row.get("refresh_request_id")
    online = _collector_online(codex_row, now)
    if previous:
        try:
            age = (now - parse_iso(previous)).total_seconds()
        except ValueError:
            age = None
        if age is not None and age < REFRESH_THROTTLE_SECONDS:
            return RefreshRequestResult(
                requested_at=previous,
                throttled=True,
                message=f"刚刚已刷新过，请 {REFRESH_THROTTLE_SECONDS} 秒后再试",
                request_id=previous_id,
                accepted=True,
                collector_online=online,
                server_time=now_iso_ms(),
            )
    request_id = (body.request_id if body and body.request_id else None) or str(uuid.uuid4())
    requested_at = now_iso()
    received_at = now_iso_ms()
    db.request_snapshot_refresh(requested_at, request_id, received_at, provider_id=provider_id)
    logger.info("remote refresh requested provider=%s id=%s at %s", provider_id or "codex", request_id, requested_at)
    return RefreshRequestResult(
        requested_at=requested_at,
        throttled=False,
        message="已请求刷新，电脑联网后会自动同步",
        request_id=request_id,
        accepted=True,
        collector_online=online,
        server_time=received_at,
    )


def _pending_from_row(row: dict) -> tuple[str | None, str | None, bool]:
    requested_at = row.get("refresh_requested_at")
    handled_at = row.get("refresh_handled_at")
    pending = False
    if requested_at:
        try:
            pending = not handled_at or parse_iso(requested_at) > parse_iso(handled_at)
        except ValueError:
            pending = True
    return requested_at, handled_at, pending


@router.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    db = request.app.state.db
    try:
        db.get_status()
        database = "ok"
    except Exception as exc:  # noqa: BLE001 - report, do not crash the health probe
        logger.exception("database health check failed")
        database = f"error: {type(exc).__name__}"
    return HealthResponse(
        status="ok",
        version=VERSION,
        server_time=now_iso(),
        database=database,
    )


@router.post("/status", response_model=UploadResult, dependencies=[Depends(require_upload_token)])
async def upload_status(payload: StatusPayload, request: Request) -> UploadResult:
    return _upload_snapshot(request, payload, provider_id=None)


@router.get("/status", response_model=StatusResponse, dependencies=[Depends(require_view_token)])
async def read_status(request: Request) -> StatusResponse:
    return _status_response(request)


@router.post("/refresh", response_model=RefreshRequestResult, dependencies=[Depends(require_view_token)])
async def request_refresh(request: Request, body: RefreshRequest | None = None) -> RefreshRequestResult:
    return _request_snapshot_refresh(request, body, provider_id=None)


@router.get("/refresh", response_model=RefreshState, dependencies=[Depends(require_upload_token)])
async def read_refresh(request: Request) -> RefreshState:
    db = request.app.state.db
    now = now_iso()
    db.mark_collector_seen(now)
    row = db.get_status() or {}
    requested_at, handled_at, pending = _pending_from_row(row)
    return RefreshState(
        requested_at=requested_at,
        handled_at=handled_at,
        pending=pending,
        request_id=row.get("refresh_request_id"),
    )


def _provider_entry(
    provider_id: str,
    spec: dict[str, object],
    row: dict,
    codex_row: dict,
    request: Request,
    current: datetime,
) -> ProviderStatusEntry:
    settings = request.app.state.settings
    fields = _build_status_fields(
        row,
        settings,
        collector_online=_collector_online(codex_row, current),
        collector_seen_at=codex_row.get("collector_seen_at"),
        now=current,
    )
    supported = bool(spec["supported"])
    balance = None
    if provider_id == "deepseek":
        deepseek = request.app.state.deepseek
        supported = deepseek.configured
        balance = deepseek.balance_model(row)
    return ProviderStatusEntry(
        provider_id=provider_id,
        name=str(spec["name"]),
        kind=spec["kind"],  # type: ignore[arg-type]
        supported=supported,
        balance=balance,
        **fields,
    )


@router.get("/providers", response_model=ProvidersResponse, dependencies=[Depends(require_view_token)])
async def list_providers(request: Request) -> ProvidersResponse:
    db = request.app.state.db
    codex_row = db.get_status() or {}
    rows = db.list_provider_statuses()
    current = _utc_now()
    providers = {
        provider_id: _provider_entry(
            provider_id, spec, rows.get(provider_id) or {}, codex_row, request, current
        )
        for provider_id, spec in PROVIDER_CATALOG.items()
    }
    return ProvidersResponse(providers=providers)


@router.get(
    "/providers/refresh",
    response_model=ProvidersRefreshResponse,
    dependencies=[Depends(require_upload_token)],
)
async def read_provider_refreshes(request: Request) -> ProvidersRefreshResponse:
    db = request.app.state.db
    db.mark_collector_seen(now_iso())
    rows = db.list_provider_statuses()
    items: dict[str, ProviderRefreshItem] = {}
    for provider_id, spec in PROVIDER_CATALOG.items():
        if not spec.get("supported"):
            continue
        row = rows.get(provider_id) or {}
        requested_at, handled_at, pending = _pending_from_row(row)
        items[provider_id] = ProviderRefreshItem(
            provider_id=provider_id,
            requested_at=requested_at,
            handled_at=handled_at,
            pending=pending,
            request_id=row.get("refresh_request_id"),
        )
    return ProvidersRefreshResponse(providers=items)


@router.get(
    "/providers/{provider_id}/status",
    response_model=ProviderStatusEntry,
    dependencies=[Depends(require_view_token)],
)
async def read_provider_status(provider_id: str, request: Request) -> ProviderStatusEntry:
    spec = _require_provider(provider_id)
    db = request.app.state.db
    codex_row = db.get_status() or {}
    row = db.get_provider_status(provider_id) or {}
    return _provider_entry(provider_id, spec, row, codex_row, request, _utc_now())


@router.post(
    "/providers/{provider_id}/status",
    response_model=UploadResult,
    dependencies=[Depends(require_upload_token)],
)
async def upload_provider_status(
    provider_id: str, payload: StatusPayload, request: Request
) -> UploadResult:
    _require_provider(provider_id)
    return _upload_snapshot(request, payload, provider_id=provider_id)


@router.post(
    "/providers/{provider_id}/refresh",
    response_model=RefreshRequestResult,
    dependencies=[Depends(require_view_token)],
)
async def request_provider_refresh(
    provider_id: str, request: Request, body: RefreshRequest | None = None
) -> RefreshRequestResult:
    spec = _require_provider(provider_id)
    if provider_id == "deepseek":
        deepseek = request.app.state.deepseek
        online = _collector_online(request.app.state.db.get_status() or {}, _utc_now())
        if not deepseek.configured:
            return RefreshRequestResult(
                requested_at=None,
                throttled=False,
                message="未配置 DEEPSEEK_BALANCE_API_KEY，当前为占位预览。",
                request_id=None,
                accepted=False,
                collector_online=online,
                server_time=now_iso_ms(),
            )
        row = request.app.state.db.get_provider_status("deepseek") or {}
        previous = row.get("updated_at")
        if previous:
            try:
                age = (_utc_now() - parse_iso(previous)).total_seconds()
            except ValueError:
                age = None
            if age is not None and age < REFRESH_THROTTLE_SECONDS:
                return RefreshRequestResult(
                    requested_at=previous,
                    throttled=True,
                    message=f"刚刚查询过，请 {REFRESH_THROTTLE_SECONDS} 秒后再试",
                    request_id=None,
                    accepted=True,
                    collector_online=online,
                    server_time=now_iso_ms(),
                )
        ok = await deepseek.refresh_once(force=True)
        now = now_iso()
        return RefreshRequestResult(
            requested_at=now,
            throttled=False,
            message="已同步 DeepSeek 最新余额" if ok else "DeepSeek 余额查询失败，请检查密钥或网络",
            request_id=body.request_id if body else None,
            accepted=ok,
            collector_online=online,
            server_time=now_iso_ms(),
        )
    if not spec.get("supported"):
        return RefreshRequestResult(
            requested_at=None,
            throttled=False,
            message=f"{spec['name']} 当前为占位页面，暂不支持自动采集。",
            request_id=None,
            accepted=False,
            collector_online=_collector_online(request.app.state.db.get_status() or {}, _utc_now()),
            server_time=now_iso_ms(),
        )
    return _request_snapshot_refresh(request, body, provider_id=provider_id)
