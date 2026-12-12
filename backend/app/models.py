"""Pydantic models for the public API.

The personal quota payload keeps the V0.1 structure
(``updated_at / source / status / windows``). Version 0.2 of the supplement
requires distinguishing the last successful collection from the last attempt,
so both request and response carry an additive ``meta`` object. No field inside
``windows`` is invented or renamed.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

WindowKey = Literal["five_hour", "weekly"]


def _parse_iso(value: str) -> datetime:
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"not an ISO-8601 timestamp: {value!r}") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"timestamp must include a timezone: {value!r}")
    return parsed


class QuotaWindow(BaseModel):
    used_percent: int = Field(ge=0, le=100)
    resets_at: int | None = None
    window_minutes: int = Field(gt=0)


class Windows(BaseModel):
    five_hour: QuotaWindow | None
    weekly: QuotaWindow | None


class UploadMeta(BaseModel):
    last_attempt_at: str | None = None
    last_error: str | None = None
    codex_cli_version: str | None = None
    codex_source: str | None = None
    refresh_handled_at: str | None = None
    refresh_request_id: str | None = None
    collector_started_at: str | None = None
    codex_started_at: str | None = None
    codex_finished_at: str | None = None

    @field_validator(
        "last_attempt_at", "refresh_handled_at", "collector_started_at",
        "codex_started_at", "codex_finished_at",
    )
    @classmethod
    def _validate_ts(cls, value: str | None) -> str | None:
        if value is not None:
            _parse_iso(value)
        return value


class StatusPayload(BaseModel):
    updated_at: str
    source: str = Field(min_length=1, max_length=64)
    status: Literal["valid", "stale", "unavailable"]
    windows: Windows
    meta: UploadMeta | None = None

    @field_validator("updated_at")
    @classmethod
    def _validate_updated_at(cls, value: str) -> str:
        _parse_iso(value)
        return value


class UploadResult(BaseModel):
    accepted: bool
    reason: str | None = None
    last_success_at: str | None = None


class ResponseMeta(BaseModel):
    last_attempt_at: str | None
    last_success_at: str | None
    last_error: str | None
    server_time: str
    stale_after_seconds: int
    refresh_requested_at: str | None
    refresh_handled_at: str | None
    refresh_request_id: str | None = None
    refresh_received_at: str | None = None
    refresh_collector_started_at: str | None = None
    refresh_codex_started_at: str | None = None
    refresh_codex_finished_at: str | None = None
    refresh_sqlite_committed_at: str | None = None
    collector_seen_at: str | None = None
    collector_online: bool = False


class StatusResponse(BaseModel):
    updated_at: str | None
    source: str | None
    status: Literal["valid", "stale", "unavailable"]
    windows: Windows
    meta: ResponseMeta


class BalanceInfo(BaseModel):
    currency: str
    total_balance: str
    granted_balance: str
    topped_up_balance: str


class DeepSeekBalance(BaseModel):
    configured: bool = False
    is_available: bool | None = None
    currency: str | None = None
    total_balance: str | None = None
    granted_balance: str | None = None
    topped_up_balance: str | None = None
    balance_infos: list[BalanceInfo] = Field(default_factory=list)


class ProviderStatusEntry(StatusResponse):
    provider_id: str
    name: str
    kind: Literal["quota", "balance"] = "quota"
    supported: bool = True
    balance: DeepSeekBalance | None = None


class ProvidersResponse(BaseModel):
    providers: dict[str, ProviderStatusEntry]


class ProviderRefreshItem(BaseModel):
    provider_id: str
    requested_at: str | None
    handled_at: str | None
    pending: bool
    request_id: str | None = None


class ProvidersRefreshResponse(BaseModel):
    providers: dict[str, ProviderRefreshItem]


class RefreshRequest(BaseModel):
    request_id: str | None = Field(default=None, max_length=80)
    client_t0: str | None = None
    client_t1: str | None = None


class RefreshRequestResult(BaseModel):
    requested_at: str | None
    throttled: bool
    message: str
    request_id: str | None = None
    accepted: bool = True
    collector_online: bool = False
    server_time: str | None = None


class RefreshState(BaseModel):
    requested_at: str | None
    handled_at: str | None
    pending: bool
    request_id: str | None = None


class HealthResponse(BaseModel):
    status: Literal["ok"]
    version: str
    server_time: str
    database: str
