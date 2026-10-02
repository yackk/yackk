"""Fetches forecast data for a city and writes weather.json.

Data source: Open-Meteo (https://open-meteo.com), a free, no-API-key weather
API. If the live call fails (network policy, outage, offline dev environment),
we fall back to a bundled sample dataset for Tokyo so the rest of the pipeline
(script/shotlist generation) can still be exercised end-to-end. The fallback is
always labeled via `data_source` in the output - it is never silently treated
as live data.

Two forecast granularities, both in the same weather.json (phase 1.5):
  - `hourly`/`temperature`/`precipitation`/`wind`/`condition_summary`: the
    original near-term (48h) block, unchanged - still drives the windy
    scene's scoring in shotlist.py.
  - `daily` (15 days) + `periods` (이번주/다음주/하이라이트, derived from
    `daily`): the extended-range data script.py now narrates. See
    _build_periods() for the 이번주/다음주 rolling-week and 주말/공휴일
    grouping logic.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
from importlib import resources
from typing import Any, Callable

import httpx

from .config import CITY_COORDS, FORECAST_DAYS_EXTENDED, FORECAST_HOURS, KR_HOLIDAYS_2026, CityLocation

logger = logging.getLogger(__name__)

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"

_WEEKDAY_KR = ["월", "화", "수", "목", "금", "토", "일"]
# Rain threshold for this_week's day-grouping (subtitles-of-a-week-style
# sentences like "화요일과 수요일은 무난하다가, 목요일부터..."). Tuned from a
# live 2026-09-01 Tokyo forecast so groups land on genuinely rainy vs calm
# runs, not every day with a stray 20% chance.
_DAY_GROUP_RAIN_THRESHOLD_PCT = 50

# Subset of WMO weather interpretation codes (used by Open-Meteo) relevant to a
# travel-weather summary. https://open-meteo.com/en/docs#weathervariables
_WEATHER_CODE_SUMMARY = {
    0: "맑음",
    1: "대체로 맑음",
    2: "부분적으로 흐림",
    3: "흐림",
    45: "안개",
    48: "짙은 안개",
    51: "약한 이슬비",
    53: "이슬비",
    55: "강한 이슬비",
    61: "약한 비",
    63: "비",
    65: "강한 비",
    71: "약한 눈",
    73: "눈",
    75: "폭설",
    80: "약한 소나기",
    81: "소나기",
    82: "강한 소나기",
    95: "뇌우",
    96: "우박을 동반한 뇌우",
    99: "강한 우박을 동반한 뇌우",
}


class WeatherFetchError(RuntimeError):
    """Raised when neither a live fetch nor the offline fallback is available."""


def _load_offline_fallback(city: str) -> dict[str, Any] | None:
    filename = f"offline_{city.lower()}.json"
    try:
        data_file = resources.files("weather_studio.data").joinpath(filename)
        if not data_file.is_file():
            return None
        return json.loads(data_file.read_text(encoding="utf-8"))
    except (ModuleNotFoundError, FileNotFoundError):
        return None


def _summarize_condition(weathercodes: list[int]) -> str:
    if not weathercodes:
        return "정보 없음"
    # Most frequent code across the forecast window drives the headline summary.
    counts: dict[int, int] = {}
    for code in weathercodes:
        counts[code] = counts.get(code, 0) + 1
    dominant = max(counts, key=lambda c: counts[c])
    return _WEATHER_CODE_SUMMARY.get(dominant, f"코드 {dominant}")


_WEEKEND_ORDINALS = ["이번 주말", "다음 주말", "그다음 주말"]


def _build_daily(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Day-level rollup for the extended (15-day) forecast (phase 1.5).

    Separate from the near-term `hourly` block above, which stays as-is and
    still drives the windy scene's near-term scoring - this is purely
    additive for the this-week/next-week/highlights narrative.
    """
    daily = payload.get("daily")
    if not daily:
        return []
    dates: list[str] = daily["time"]
    temp_max: list[float] = daily.get("temperature_2m_max", [])
    temp_min: list[float] = daily.get("temperature_2m_min", [])
    precip_sum: list[float] = daily.get("precipitation_sum", [])
    precip_prob: list[int] = daily.get("precipitation_probability_max", [])
    weathercodes: list[int] = daily.get("weather_code", [])
    wind_max: list[float] = daily.get("wind_speed_10m_max", [])

    result = []
    for i, date_str in enumerate(dates):
        d = date.fromisoformat(date_str)
        holiday_name = KR_HOLIDAYS_2026.get(date_str)
        code = weathercodes[i] if i < len(weathercodes) else None
        result.append(
            {
                "date": date_str,
                "weekday_kr": _WEEKDAY_KR[d.weekday()],
                "temp_min": temp_min[i] if i < len(temp_min) else None,
                "temp_max": temp_max[i] if i < len(temp_max) else None,
                "precipitation_mm": precip_sum[i] if i < len(precip_sum) else None,
                "precipitation_probability_pct": precip_prob[i] if i < len(precip_prob) else None,
                "condition_summary": _WEATHER_CODE_SUMMARY.get(code, f"코드 {code}") if code is not None else "정보 없음",
                "wind_max_kmh": wind_max[i] if i < len(wind_max) else None,
                "is_weekend": d.weekday() >= 5,
                "is_holiday": holiday_name is not None,
                "holiday_name": holiday_name,
            }
        )
    return result


def _is_rainy_day(day: dict[str, Any]) -> bool:
    return (day.get("precipitation_probability_pct") or 0) >= _DAY_GROUP_RAIN_THRESHOLD_PCT


def _group_consecutive_days(days: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Collapse a run of daily entries into consecutive 맑음/비 runs, e.g. so
    script.py can group all of a week's clear-day ranges into one sentence
    and all its rain-day ranges into another (see script.py:_week_sentence)
    instead of alternating clause-by-clause through the week chronologically.
    Used for both this_week and next_week. Each group also carries
    `precipitation_mm_avg` (mean daily precip across the run) so script.py
    can quote an actual mm figure instead of just "비 소식이 있어요"."""
    groups: list[dict[str, Any]] = []
    for d in days:
        label = "비" if _is_rainy_day(d) else "맑음"
        precip = d.get("precipitation_mm") or 0.0
        if groups and groups[-1]["label"] == label:
            g = groups[-1]
            g["weekday_end"] = d["weekday_kr"]
            g["date_end"] = d["date"]
            g["_precip_sum"] += precip
            g["_day_count"] += 1
        else:
            groups.append(
                {
                    "label": label,
                    "weekday_start": d["weekday_kr"],
                    "weekday_end": d["weekday_kr"],
                    "date_start": d["date"],
                    "date_end": d["date"],
                    "_precip_sum": precip,
                    "_day_count": 1,
                }
            )
    for g in groups:
        g["precipitation_mm_avg"] = round(g.pop("_precip_sum") / g.pop("_day_count"), 1)
    return groups


def _period_summary(days: list[dict[str, Any]]) -> dict[str, Any]:
    if not days:
        return {
            "date_start": None, "date_end": None, "temp_min": None, "temp_max": None,
            "condition_summary": "정보 없음", "rain_days": 0,
        }
    temps_min = [d["temp_min"] for d in days if d["temp_min"] is not None]
    temps_max = [d["temp_max"] for d in days if d["temp_max"] is not None]
    counts: dict[str, int] = {}
    for d in days:
        counts[d["condition_summary"]] = counts.get(d["condition_summary"], 0) + 1
    dominant = max(counts, key=lambda c: counts[c]) if counts else "정보 없음"
    return {
        "date_start": days[0]["date"],
        "date_end": days[-1]["date"],
        "temp_min": min(temps_min) if temps_min else None,
        "temp_max": max(temps_max) if temps_max else None,
        "condition_summary": dominant,
        "rain_days": sum(1 for d in days if _is_rainy_day(d)),
    }


def _build_highlights(daily: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Weekend/holiday call-outs across the full 15-day window, grouping
    adjacent days of the same kind (a weekend, or the same named holiday)
    into one entry - e.g. 토+일 becomes a single "이번 주말" highlight, not
    two."""
    highlights: list[dict[str, Any]] = []
    weekend_count = 0
    current: dict[str, Any] | None = None

    for d in daily:
        if not (d["is_weekend"] or d["is_holiday"]):
            current = None
            continue

        same_kind = current is not None and (
            (d["is_holiday"] and current["holiday_name"] == d["holiday_name"])
            or (not d["is_holiday"] and not current["holiday_name"])
        )
        is_adjacent = current is not None and date.fromisoformat(d["date"]) == date.fromisoformat(
            current["date_end"]
        ) + timedelta(days=1)

        precip = d.get("precipitation_mm") or 0.0
        if current is not None and same_kind and is_adjacent:
            current["date_end"] = d["date"]
            current["weekday_end"] = d["weekday_kr"]
            if d["temp_min"] is not None:
                current["temp_min"] = min(current["temp_min"], d["temp_min"])
            if d["temp_max"] is not None:
                current["temp_max"] = max(current["temp_max"], d["temp_max"])
            current["days_count"] += 1
            current["rain_days"] += 1 if _is_rainy_day(d) else 0
            current["_precip_sum"] += precip
            continue

        if d["is_holiday"]:
            label = d["holiday_name"]
        else:
            weekend_count += 1
            label = _WEEKEND_ORDINALS[min(weekend_count, len(_WEEKEND_ORDINALS)) - 1]

        current = {
            "label": label,
            "holiday_name": d["holiday_name"],
            "date_start": d["date"],
            "date_end": d["date"],
            "weekday_start": d["weekday_kr"],
            "weekday_end": d["weekday_kr"],
            "temp_min": d["temp_min"],
            "temp_max": d["temp_max"],
            "days_count": 1,
            "rain_days": 1 if _is_rainy_day(d) else 0,
            "_precip_sum": precip,
        }
        highlights.append(current)

    for h in highlights:
        h["precipitation_mm_avg"] = round(h.pop("_precip_sum") / h["days_count"], 1)

    return highlights


def _build_periods(daily: list[dict[str, Any]]) -> dict[str, Any]:
    """이번주/다음주/하이라이트 summary, per phase 1.5: rolling 7-day windows
    (not calendar-week-aligned - see CHANGELOG.md for why), built from the
    same `daily` array regardless of whether it came from a live Open-Meteo
    call or the offline fallback, so the schema is always identical."""
    this_week_days = daily[:7]
    next_week_days = daily[7:15]

    this_week = _period_summary(this_week_days)
    this_week["day_groups"] = _group_consecutive_days(this_week_days)
    next_week = _period_summary(next_week_days)
    next_week["day_groups"] = _group_consecutive_days(next_week_days)

    return {
        "this_week": this_week,
        "next_week": next_week,
        "highlights": _build_highlights(daily),
    }


def _parse_open_meteo_response(city: str, location: CityLocation, payload: dict[str, Any]) -> dict[str, Any]:
    hourly = payload["hourly"]
    times: list[str] = hourly["time"][:FORECAST_HOURS]
    temps: list[float] = hourly["temperature_2m"][:FORECAST_HOURS]
    precip_mm: list[float] = hourly["precipitation"][:FORECAST_HOURS]
    precip_prob: list[int] = hourly.get("precipitation_probability", [])[:FORECAST_HOURS]
    wind_speed: list[float] = hourly["wind_speed_10m"][:FORECAST_HOURS]
    wind_dir: list[int] = hourly["wind_direction_10m"][:FORECAST_HOURS]
    weathercodes: list[int] = hourly.get("weather_code", [])[:FORECAST_HOURS]

    hours_with_rain = sum(1 for mm in precip_mm if mm > 0)
    daily = _build_daily(payload)

    return {
        "city": city,
        "coordinates": {"lat": location.lat, "lon": location.lon},
        "timezone": location.timezone,
        "forecast_range": {
            "start": times[0] if times else None,
            "end": times[-1] if times else None,
            "hours": len(times),
        },
        "temperature": {
            "min": min(temps) if temps else None,
            "max": max(temps) if temps else None,
            "unit": "celsius",
        },
        "precipitation": {
            "total_mm": round(sum(precip_mm), 1),
            "max_probability_pct": max(precip_prob) if precip_prob else None,
            "hours_with_rain": hours_with_rain,
        },
        "wind": {
            "max_speed_kmh": max(wind_speed) if wind_speed else None,
            "dominant_direction_deg": wind_dir[wind_speed.index(max(wind_speed))] if wind_speed else None,
        },
        "condition_summary": _summarize_condition(weathercodes),
        "hourly": [
            {
                "time": times[i],
                "temperature_c": temps[i],
                "precipitation_mm": precip_mm[i],
                "precipitation_probability_pct": precip_prob[i] if i < len(precip_prob) else None,
                "wind_speed_kmh": wind_speed[i],
                "weather_code": weathercodes[i] if i < len(weathercodes) else None,
            }
            for i in range(len(times))
        ],
        "daily": daily,
        "periods": _build_periods(daily),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "data_source": "open-meteo (live)",
    }


def fetch_weather(
    city: str,
    http_get: Callable[..., httpx.Response] | None = None,
) -> dict[str, Any]:
    """Fetch a 48h forecast for `city` and return the weather.json payload.

    `http_get` is injectable for tests (signature-compatible with `httpx.get`);
    production code omits it and hits the real Open-Meteo API.
    """
    if city not in CITY_COORDS:
        raise ValueError(f"Unknown city: {city}. Add it to config.CITY_COORDS first.")
    location = CITY_COORDS[city]

    getter = http_get or httpx.get
    params = {
        "latitude": location.lat,
        "longitude": location.lon,
        "hourly": ",".join(
            [
                "temperature_2m",
                "precipitation",
                "precipitation_probability",
                "weather_code",
                "wind_speed_10m",
                "wind_direction_10m",
            ]
        ),
        "daily": ",".join(
            [
                "weather_code",
                "temperature_2m_max",
                "temperature_2m_min",
                "precipitation_sum",
                "precipitation_probability_max",
                "wind_speed_10m_max",
            ]
        ),
        "forecast_days": FORECAST_DAYS_EXTENDED,
        "timezone": location.timezone,
    }

    try:
        response = getter(OPEN_METEO_URL, params=params, timeout=15.0)
        response.raise_for_status()
        payload = response.json()
        return _parse_open_meteo_response(city, location, payload)
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        logger.warning("Live weather fetch failed (%s: %s); falling back to offline sample data.", type(exc).__name__, exc)
        fallback = _load_offline_fallback(city)
        if fallback is None:
            raise WeatherFetchError(
                f"Live fetch failed and no offline fallback exists for {city!r}."
            ) from exc
        fallback = dict(fallback)
        fallback["generated_at"] = datetime.now(timezone.utc).isoformat()
        fallback["data_source"] = "offline_fallback"
        # Same period-building logic as the live path, so the schema is
        # identical regardless of source - see _build_periods docstring.
        fallback["periods"] = _build_periods(fallback.get("daily", []))
        return fallback


def write_weather_json(city: str, out_path, http_get: Callable[..., httpx.Response] | None = None) -> dict[str, Any]:
    data = fetch_weather(city, http_get=http_get)
    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data
