"""Read-only DeepSeek account balance adapter (`GET /user/balance`).

The API key lives exclusively in backend configuration (``DEEPSEEK_BALANCE_API_KEY``)
and is never persisted to SQLite, logs, or frontend storage.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

from .config import Settings
from .models import BalanceInfo, DeepSeekBalance
from .storage import Database
from .timeutil import age_seconds, now_iso, now_iso_ms

logger = logging.getLogger("codex_clock.deepseek")

PROVIDER_ID = "deepseek"
MANUAL_THROTTLE_SECONDS = 30


def _pick_primary_balance(infos: list[BalanceInfo]) -> BalanceInfo | None:
    if not infos:
        return None
    for item in infos:
        if item.currency.upper() == "CNY":
            return item
    return infos[0]


def parse_deepseek_balance(raw: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize DeepSeek `/user/balance` JSON without storing secrets."""
    if not isinstance(raw, dict):
        raise ValueError("DeepSeek response must be a JSON object")
    is_available = raw.get("is_available")
    if not isinstance(is_available, bool):
        raise ValueError("DeepSeek response missing boolean 'is_available'")
    raw_infos = raw.get("balance_infos")
    if not isinstance(raw_infos, list):
        raise ValueError("DeepSeek response missing list 'balance_infos'")

    infos: list[BalanceInfo] = []
    for entry in raw_infos:
        if not isinstance(entry, dict):
            continue
        currency = str(entry.get("currency") or "").strip().upper()
        total = str(entry.get("total_balance") if entry.get("total_balance") is not None else "").strip()
        granted = str(entry.get("granted_balance") if entry.get("granted_balance") is not None else "0.00").strip()
        topped = str(entry.get("topped_up_balance") if entry.get("topped_up_balance") is not None else "0.00").strip()
        if not currency or not total:
            continue
        infos.append(
            BalanceInfo(
                currency=currency,
                total_balance=total,
                granted_balance=granted,
                topped_up_balance=topped,
            )
        )

    primary = _pick_primary_balance(infos)
    return {
        "is_available": is_available,
        "currency": primary.currency if primary else None,
        "total_balance": primary.total_balance if primary else None,
        "granted_balance": primary.granted_balance if primary else None,
        "topped_up_balance": primary.topped_up_balance if primary else None,
        "balance_infos": [item.model_dump() for item in infos],
    }


class DeepSeekBalanceClient:
    def __init__(
        self,
        db: Database,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.transport = transport
        self._stop_event = asyncio.Event()
        self._lock = asyncio.Lock()

    @property
    def configured(self) -> bool:
        return bool(self.settings.deepseek_balance_api_key)

    def _redact(self, text: str) -> str:
        key = self.settings.deepseek_balance_api_key
        if key and key in text:
            text = text.replace(key, "***")
        return text[:400]

    def _is_fresh(self, row: dict[str, Any] | None, ttl_seconds: int) -> bool:
        if not row or not row.get("updated_at") or not row.get("payload"):
            return False
        age = age_seconds(row["updated_at"])
        return age is not None and age < ttl_seconds

    async def refresh_once(self, *, force: bool = False) -> bool:
        if not self.configured:
            return False

        async with self._lock:
            row = self.db.get_provider_status(PROVIDER_ID)
            ttl = MANUAL_THROTTLE_SECONDS if force else self.settings.deepseek_refresh_seconds
            if self._is_fresh(row, ttl):
                return True

            attempt_at = now_iso()
            headers = {
                "Authorization": f"Bearer {self.settings.deepseek_balance_api_key}",
                "Accept": "application/json",
            }
            try:
                async with httpx.AsyncClient(
                    timeout=self.settings.deepseek_timeout_seconds,
                    transport=self.transport,
                ) as client:
                    res = await client.get(self.settings.deepseek_balance_url, headers=headers)
                    res.raise_for_status()
                    parsed = parse_deepseek_balance(res.json())
            except httpx.HTTPStatusError as exc:
                msg = self._redact(f"HTTP {exc.response.status_code}: {exc.response.text[:160]}")
                self.db.record_snapshot_attempt(attempt_at, msg, provider_id=PROVIDER_ID)
                logger.warning("DeepSeek balance check failed: HTTP %s", exc.response.status_code)
                return False
            except (httpx.HTTPError, ValueError) as exc:
                msg = self._redact(f"{type(exc).__name__}: {exc}")
                self.db.record_snapshot_attempt(attempt_at, msg, provider_id=PROVIDER_ID)
                logger.warning("DeepSeek balance check failed: %s", type(exc).__name__)
                return False

            fetched_at = now_iso()
            snapshot = {
                "updated_at": fetched_at,
                "source": "deepseek_user_balance",
                "status": "valid",
                "windows": {"five_hour": None, "weekly": None},
                "balance": parsed,
            }
            self.db.record_snapshot_attempt(attempt_at, None, provider_id=PROVIDER_ID)
            self.db.save_snapshot(snapshot, fetched_at, fetched_at, provider_id=PROVIDER_ID)
            self.db.mark_snapshot_refresh_handled(
                fetched_at,
                committed_at=now_iso_ms(),
                provider_id=PROVIDER_ID,
            )
            logger.info("DeepSeek balance updated currency=%s available=%s", parsed.get("currency"), parsed.get("is_available"))
            return True

    def balance_model(self, row: dict[str, Any] | None = None) -> DeepSeekBalance:
        if not self.configured:
            return DeepSeekBalance(configured=False)
        data = row if row is not None else (self.db.get_provider_status(PROVIDER_ID) or {})
        payload = data.get("payload") or {}
        raw_balance = payload.get("balance")
        if not isinstance(raw_balance, dict):
            return DeepSeekBalance(configured=True)
        return DeepSeekBalance(configured=True, **raw_balance)

    def stop(self) -> None:
        self._stop_event.set()

    async def run_forever(self) -> None:
        while not self._stop_event.is_set():
            try:
                await self.refresh_once(force=False)
            except Exception:  # noqa: BLE001
                logger.exception("unexpected DeepSeek balance worker error")
            try:
                await asyncio.wait_for(
                    self._stop_event.wait(),
                    timeout=self.settings.deepseek_refresh_seconds,
                )
            except asyncio.TimeoutError:
                continue
