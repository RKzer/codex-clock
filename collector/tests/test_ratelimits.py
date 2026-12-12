from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from codex_clock_collector.errors import RateLimitParseError, TimeUnitError
from codex_clock_collector.ratelimits import normalize_rolling_full_resets, parse_rate_limits


def window(used: int, minutes: int, resets: int | None = 1796455592) -> dict:
    return {"usedPercent": used, "windowDurationMins": minutes, "resetsAt": resets}


def response(primary: dict | None, secondary: dict | None, limit_id: str = "codex") -> dict:
    bucket = {"limitId": limit_id, "primary": primary, "secondary": secondary}
    return {"rateLimits": bucket, "rateLimitsByLimitId": {limit_id: bucket}}


def test_parses_real_shape() -> None:
    parsed = parse_rate_limits(response(window(35, 300), window(60, 10080, 1796894920)))
    assert parsed.five_hour is not None and parsed.five_hour.used_percent == 35
    assert parsed.five_hour.window_minutes == 300
    assert parsed.weekly is not None and parsed.weekly.used_percent == 60
    assert parsed.weekly.resets_at == 1796894920
    assert parsed.bucket_path == "rateLimitsByLimitId.codex"


def test_identifies_windows_by_duration_not_position() -> None:
    parsed = parse_rate_limits(response(window(60, 10080, 1796894920), window(35, 300)))
    assert parsed.five_hour is not None and parsed.five_hour.used_percent == 35
    assert parsed.weekly is not None and parsed.weekly.used_percent == 60


def test_missing_period_stays_null() -> None:
    parsed = parse_rate_limits(response(window(35, 300), None))
    assert parsed.five_hour is not None
    assert parsed.weekly is None
    assert parsed.as_windows()["weekly"] is None


def test_only_codex_bucket_is_used() -> None:
    payload = {
        "rateLimitsByLimitId": {
            "other-model": {"limitId": "other-model", "primary": window(99, 300), "secondary": None}
        }
    }
    with pytest.raises(RateLimitParseError) as excinfo:
        parse_rate_limits(payload)
    assert "other-model" in (excinfo.value.detail or "")


def test_non_codex_single_bucket_is_rejected() -> None:
    payload = {"rateLimits": {"limitId": "something", "primary": window(1, 300)}}
    with pytest.raises(RateLimitParseError):
        parse_rate_limits(payload)


def test_millisecond_timestamp_is_reported_not_converted() -> None:
    payload = response(window(35, 300, 1796455592000), window(60, 10080))
    with pytest.raises(TimeUnitError) as excinfo:
        parse_rate_limits(payload)
    assert "milliseconds" in excinfo.value.message
    assert "1796455592000" in (excinfo.value.detail or "")


def test_implausible_timestamp_is_reported() -> None:
    with pytest.raises(TimeUnitError):
        parse_rate_limits(response(window(35, 300, 12345), window(60, 10080)))


def test_null_reset_is_allowed() -> None:
    parsed = parse_rate_limits(response(window(35, 300, None), window(60, 10080)))
    assert parsed.five_hour is not None and parsed.five_hour.resets_at is None


def test_unknown_duration_is_ignored_with_anomaly() -> None:
    parsed = parse_rate_limits(response(window(35, 300), window(10, 43800)))
    assert parsed.five_hour is not None
    assert parsed.weekly is None
    assert any("43800" in item for item in parsed.anomalies)


def test_duplicate_duration_keeps_first() -> None:
    payload = response(window(35, 300), window(60, 10080))
    payload["rateLimitsByLimitId"]["codex"]["primary"] = window(11, 300)
    payload["rateLimitsByLimitId"]["codex"]["secondary"] = window(22, 300)
    parsed = parse_rate_limits(payload)
    assert parsed.five_hour is not None
    assert parsed.weekly is None
    assert parsed.five_hour.used_percent in (11, 22)
    assert any("duplicate" in item for item in parsed.anomalies)


def test_out_of_range_percent_is_rejected() -> None:
    with pytest.raises(RateLimitParseError):
        parse_rate_limits(response(window(101, 300), window(60, 10080)))


def test_used_percent_bool_is_rejected() -> None:
    bad = copy.deepcopy(window(0, 300))
    bad["usedPercent"] = True
    with pytest.raises(RateLimitParseError):
        parse_rate_limits(response(bad, window(60, 10080)))


def test_full_quota_rolling_reset_becomes_unknown() -> None:
    now = 1796462407  # 2026-12-05T17:20:07+08:00
    payload = response(window(0, 300, now + 300 * 60), window(46, 10080, 1796894920))
    parsed = normalize_rolling_full_resets(parse_rate_limits(payload), now)
    assert parsed.five_hour is not None
    assert parsed.five_hour.used_percent == 0
    assert parsed.five_hour.resets_at is None
    assert any("rolling resetsAt" in item for item in parsed.anomalies)
    assert parsed.weekly is not None and parsed.weekly.resets_at == 1796894920


def test_full_quota_fixed_reset_is_preserved() -> None:
    now = 1796462407
    fixed = now + 2 * 3600
    payload = response(window(0, 300, fixed), window(46, 10080, 1796894920))
    parsed = normalize_rolling_full_resets(parse_rate_limits(payload), now)
    assert parsed.five_hour is not None and parsed.five_hour.resets_at == fixed


def test_full_rolling_reset_with_clock_lag_is_unknown() -> None:
    now = 1796462407
    # Real sample was ~6 minutes behind now+300min due to app-server update lag.
    payload = response(window(0, 300, now + 300 * 60 - 360), window(46, 10080, 1796894920))
    parsed = normalize_rolling_full_resets(parse_rate_limits(payload), now)
    assert parsed.five_hour is not None and parsed.five_hour.resets_at is None


def test_non_full_rolling_reset_is_preserved() -> None:
    now = 1796462407
    payload = response(window(35, 300, now + 300 * 60), window(60, 10080, 1796894920))
    parsed = normalize_rolling_full_resets(parse_rate_limits(payload), now)
    assert parsed.five_hour is not None and parsed.five_hour.resets_at == now + 300 * 60


def test_rolling_normalization_is_per_window() -> None:
    now = 1796462407
    weekly_rolling = now + 7 * 24 * 3600
    payload = response(window(0, 300, now + 300 * 60), window(0, 10080, weekly_rolling))
    parsed = normalize_rolling_full_resets(parse_rate_limits(payload), now)
    assert parsed.five_hour is not None and parsed.five_hour.resets_at is None
    assert parsed.weekly is not None and parsed.weekly.resets_at is None


def test_redacted_real_full_rolling_sample_is_normalized() -> None:
    raw = json.loads(
        (Path(__file__).parent / "fixtures" / "rate_limits_full_rolling.json").read_text(
            encoding="utf-8"
        )
    )
    parsed = normalize_rolling_full_resets(parse_rate_limits(raw), 1796462407)
    assert parsed.five_hour is not None
    assert parsed.five_hour.used_percent == 0
    assert parsed.five_hour.resets_at is None
    assert parsed.weekly is not None
    assert parsed.weekly.resets_at == 1796894921
