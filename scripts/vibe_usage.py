from __future__ import annotations

import json
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import requests

from .config import (
    INCREMENTAL_DAYS,
    TIMEZONE_NAME,
    VIBE_USAGE_API_URL,
    VIBE_USAGE_CACHE_PATH,
    VIBE_USAGE_START_DATE,
)


def _format_utc_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _load_cache(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"timezone": TIMEZONE_NAME, "updated_at": "", "daily": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data.get("daily"), dict):
            data["daily"] = {}
        return data
    except (OSError, json.JSONDecodeError):
        return {"timezone": TIMEZONE_NAME, "updated_at": "", "daily": {}}


def _empty_day() -> dict[str, Any]:
    return {
        "total_tokens": 0,
        "cached_input_tokens": 0,
        "cache_creation_tokens": 0,
        "all_tokens": 0,
        "estimated_cost": 0.0,
    }


def _recompute_summary(daily: dict[str, dict[str, Any]]) -> dict[str, Any]:
    total_all = sum(int(v.get("all_tokens", 0)) for v in daily.values())
    total_non_cached = sum(int(v.get("total_tokens", 0)) for v in daily.values())
    total_cached = sum(int(v.get("cached_input_tokens", 0)) for v in daily.values())
    total_cost = round(sum(float(v.get("estimated_cost", 0.0)) for v in daily.values()), 4)
    active_days = sum(1 for v in daily.values() if int(v.get("all_tokens", 0)) > 0)
    return {
        "all_tokens": total_all,
        "total_tokens": total_non_cached,
        "cached_input_tokens": total_cached,
        "estimated_cost": total_cost,
        "active_days": active_days,
        "tracked_days": len(daily),
    }


def update_vibe_usage_cache(
    token: str | None,
    cache_path: Path = VIBE_USAGE_CACHE_PATH,
    force_full: bool = False,
    incremental_days: int = INCREMENTAL_DAYS,
    tz_name: str = TIMEZONE_NAME,
    api_url: str = VIBE_USAGE_API_URL,
) -> dict[str, Any]:
    """Fetch Vibe Usage API data incrementally (last N days) or full from 2026-01-01."""
    cache = _load_cache(cache_path)
    daily: dict[str, dict[str, Any]] = cache["daily"]

    if not token:
        if daily:
            print("[vibe_usage] no token provided, reusing existing cache")
            return cache
        raise RuntimeError("VIBE_USAGE_TOKEN is required when no vibe usage cache exists")

    tz = ZoneInfo(tz_name)
    today = datetime.now(tz).date()
    floor_date = date.fromisoformat(VIBE_USAGE_START_DATE)

    if force_full or not daily:
        start_date = floor_date
        mode = "full"
    else:
        start_date = max(floor_date, today - timedelta(days=incremental_days - 1))
        mode = "incremental"

    from_dt = datetime(start_date.year, start_date.month, start_date.day, tzinfo=tz)
    to_date = today + timedelta(days=1)
    to_dt = datetime(to_date.year, to_date.month, to_date.day, tzinfo=tz)

    params = {
        "from": _format_utc_iso(from_dt),
        "to": _format_utc_iso(to_dt),
        "granularity": "day",
        "tz": tz_name,
    }
    headers = {"Authorization": f"Bearer {token}", "User-Agent": "entr0pia-profile-stats/1.0"}
    last_err: Exception | None = None
    payload: dict[str, Any] | None = None
    for attempt in range(1, 4):
        try:
            resp = requests.get(
                api_url,
                params=params,
                headers=headers,
                timeout=60,
            )
            resp.raise_for_status()
            payload = resp.json()
            break
        except requests.exceptions.RequestException as exc:
            last_err = exc
            if attempt < 3:
                time.sleep(1.5 * attempt)
    if payload is None:
        assert last_err is not None
        raise last_err
    buckets = payload.get("buckets") or []

    fresh: dict[str, dict[str, Any]] = {}
    cursor = start_date
    while cursor <= today:
        fresh[cursor.isoformat()] = _empty_day()
        cursor += timedelta(days=1)

    for bucket in buckets:
        bucket_start = bucket.get("bucketStart")
        if not bucket_start:
            continue
        dt_local = datetime.fromisoformat(bucket_start.replace("Z", "+00:00")).astimezone(tz)
        date_key = dt_local.strftime("%Y-%m-%d")
        if date_key not in fresh:
            continue
        total_tok = int(bucket.get("totalTokens", 0) or 0)
        cached_tok = int(bucket.get("cachedInputTokens", 0) or 0)
        cache_create_tok = int(bucket.get("cacheCreation5mTokens", 0) or 0) + int(
            bucket.get("cacheCreation1hTokens", 0) or 0
        )
        cost = float(bucket.get("estimatedCost", 0.0) or 0.0)

        entry = fresh[date_key]
        entry["total_tokens"] += total_tok
        entry["cached_input_tokens"] += cached_tok
        entry["cache_creation_tokens"] += cache_create_tok
        entry["all_tokens"] += total_tok + cached_tok + cache_create_tok
        entry["estimated_cost"] = round(entry["estimated_cost"] + cost, 6)

    for date_key, entry in fresh.items():
        daily[date_key] = entry

    sorted_daily = dict(sorted(daily.items()))
    cache["timezone"] = tz_name
    cache["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    cache["daily"] = sorted_daily
    cache["summary"] = _recompute_summary(sorted_daily)

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(
        json.dumps(cache, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"[vibe_usage] mode={mode}, window={start_date.isoformat()}..{today.isoformat()}, "
        f"buckets={len(buckets)}, all_tokens={cache['summary']['all_tokens']}"
    )
    return cache
