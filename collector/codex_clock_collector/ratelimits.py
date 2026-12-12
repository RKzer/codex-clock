"""Parse `account/rateLimits/read` into the V0.1 quota payload.

Rules from the supplement:
* only the Codex bucket (``limitId == "codex"``) is displayed; other buckets are
  never mixed in;
* windows are classified by ``windowDurationMins`` (300 / 10080), never by
  their position in ``primary`` / ``secondary``;
* ``resetsAt`` is Unix seconds per the version-matched schema; an unexpected
  unit is reported, never silently converted;
* a missing period stays ``null``.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any

from .errors import RateLimitParseError, TimeUnitError

FIVE_HOUR_MINUTES = 300
WEEKLY_MINUTES = 10080
MIN_UNIX_SECONDS = 946684800  # 2000-01-01T00:00:00Z
MAX_UNIX_SECONDS = 4102444800  # 2100-01-01T00:00:00Z
FULL_ROLLING_TOLERANCE_SECONDS = 900


@dataclass(frozen=True)
class QuotaWindow:
    used_percent: int
    resets_at: int | None
    window_minutes: int

    def as_dict(self) -> dict[str, int | None]:
        return {
            "used_percent": self.used_percent,
            "resets_at": self.resets_at,
            "window_minutes": self.window_minutes,
        }


@dataclass
class ParsedQuota:
    five_hour: QuotaWindow | None
    weekly: QuotaWindow | None
    limit_id: str
    bucket_path: str
    anomalies: list[str] = field(default_factory=list)

    def as_windows(self) -> dict[str, dict[str, int | None] | None]:
        return {
            "five_hour": self.five_hour.as_dict() if self.five_hour else None,
            "weekly": self.weekly.as_dict() if self.weekly else None,
        }


def _select_codex_bucket(response: dict[str, Any]) -> tuple[dict[str, Any], str, list[str]]:
    anomalies: list[str] = []
    by_id = response.get("rateLimitsByLimitId")
    if isinstance(by_id, dict) and by_id:
        bucket = by_id.get("codex")
        if isinstance(bucket, dict):
            if bucket.get("limitId") not in (None, "codex"):
                anomalies.append(
                    f"bucket key 'codex' reported limitId={bucket.get('limitId')!r}"
                )
            return bucket, "rateLimitsByLimitId.codex", anomalies
        others = ", ".join(sorted(str(key) for key in by_id))
        raise RateLimitParseError(
            "no Codex quota bucket in rateLimitsByLimitId; refusing to display other limits",
            detail=f"available limitIds: {others}",
        )

    single = response.get("rateLimits")
    if isinstance(single, dict):
        limit_id = single.get("limitId")
        if limit_id == "codex":
            return single, "rateLimits", anomalies
        raise RateLimitParseError(
            "rateLimits.limitId is not 'codex'; refusing to guess ownership",
            detail=f"limitId={limit_id!r}",
        )

    raise RateLimitParseError("response contains neither rateLimits nor rateLimitsByLimitId")


def _parse_used_percent(value: Any, slot: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise RateLimitParseError(f"{slot}.usedPercent must be an integer", detail=repr(value))
    if not 0 <= value <= 100:
        raise RateLimitParseError(f"{slot}.usedPercent out of range: {value}")
    return value


def _parse_resets_at(value: Any, slot: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise RateLimitParseError(f"{slot}.resetsAt must be an integer or null", detail=repr(value))
    digits = len(str(abs(value)))
    if digits == 13:
        raise TimeUnitError(
            f"{slot}.resetsAt looks like Unix milliseconds (13 digits); "
            "the schema requires Unix seconds and silent conversion is forbidden",
            detail=f"resetsAt={value}",
        )
    if digits != 10 or not MIN_UNIX_SECONDS <= value <= MAX_UNIX_SECONDS:
        raise TimeUnitError(
            f"{slot}.resetsAt is not a plausible Unix-seconds timestamp",
            detail=f"resetsAt={value} digits={digits}",
        )
    return value


def _parse_window(raw: dict[str, Any], slot: str) -> QuotaWindow | None:
    duration = raw.get("windowDurationMins")
    if duration is None:
        return None
    if isinstance(duration, bool) or not isinstance(duration, int):
        raise RateLimitParseError(f"{slot}.windowDurationMins must be an integer", detail=repr(duration))
    used = _parse_used_percent(raw.get("usedPercent"), slot)
    resets = _parse_resets_at(raw.get("resetsAt"), slot)
    return QuotaWindow(used_percent=used, resets_at=resets, window_minutes=duration)


def parse_rate_limits(response: dict[str, Any]) -> ParsedQuota:
    bucket, path, anomalies = _select_codex_bucket(response)
    five_hour: QuotaWindow | None = None
    weekly: QuotaWindow | None = None
    seen: set[int] = set()

    for slot in ("primary", "secondary"):
        raw = bucket.get(slot)
        if raw is None:
            continue
        if not isinstance(raw, dict):
            raise RateLimitParseError(f"{path}.{slot} is not an object", detail=repr(raw))
        window = _parse_window(raw, f"{path}.{slot}")
        if window is None:
            anomalies.append(f"{slot}: missing windowDurationMins, window ignored")
            continue
        if window.window_minutes not in (FIVE_HOUR_MINUTES, WEEKLY_MINUTES):
            anomalies.append(
                f"{slot}: unrecognised windowDurationMins={window.window_minutes}, ignored"
            )
            continue
        if window.window_minutes in seen:
            anomalies.append(
                f"{slot}: duplicate {window.window_minutes}-minute window, first one kept"
            )
            continue
        seen.add(window.window_minutes)
        if window.window_minutes == FIVE_HOUR_MINUTES:
            five_hour = window
        else:
            weekly = window

    if five_hour is None and weekly is None:
        raise RateLimitParseError(
            "no 300-minute or 10080-minute window found in the Codex bucket",
            detail=f"bucket={path}",
        )

    limit_id = str(bucket.get("limitId") or "codex")
    return ParsedQuota(
        five_hour=five_hour,
        weekly=weekly,
        limit_id=limit_id,
        bucket_path=path,
        anomalies=anomalies,
    )


def normalize_rolling_full_resets(
    parsed: ParsedQuota,
    now_epoch: float,
    tolerance_seconds: int = FULL_ROLLING_TOLERANCE_SECONDS,
) -> ParsedQuota:
    """Treat a full window's rolling ``now + duration`` placeholder as unknown.

    Codex can return ``usedPercent=0`` together with a ``resetsAt`` that advances
    on every read (the next 5h window has not actually started).  Using that
    value would make every sync look like a brand-new countdown.  A genuinely
    fixed reset timestamp is kept; only values close to ``now + duration`` are
    discarded.
    """
    anomalies = list(parsed.anomalies)

    def normalize(window: QuotaWindow | None, label: str) -> QuotaWindow | None:
        if window is None or window.used_percent != 0 or window.resets_at is None:
            return window
        expected = now_epoch + window.window_minutes * 60
        if abs(window.resets_at - expected) <= tolerance_seconds:
            anomalies.append(
                f"{label}: full quota has rolling resetsAt={window.resets_at} "
                "near now+window; reset treated as unknown"
            )
            return replace(window, resets_at=None)
        return window

    return ParsedQuota(
        five_hour=normalize(parsed.five_hour, "five_hour"),
        weekly=normalize(parsed.weekly, "weekly"),
        limit_id=parsed.limit_id,
        bucket_path=parsed.bucket_path,
        anomalies=anomalies,
    )
