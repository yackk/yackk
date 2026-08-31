"""Fetches 48h forecast data for a city and writes weather.json.

Data source: Open-Meteo (https://open-meteo.com), a free, no-API-key weather
API. If the live call fails (network policy, outage, offline dev environment),
we fall back to a bundled sample dataset for Tokyo so the rest of the pipeline
(script/shotlist generation) can still be exercised end-to-end. The fallback is
always labeled via `data_source` in the output - it is never silently treated
as live data.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict
from datetime import datetime, timezone
from importlib import resources
from typing import Any, Callable

import httpx

from .config import CITY_COORDS, FORECAST_HOURS, CityLocation

logger = logging.getLogger(__name__)

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"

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
        "forecast_days": 2,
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
        return fallback


def write_weather_json(city: str, out_path, http_get: Callable[..., httpx.Response] | None = None) -> dict[str, Any]:
    data = fetch_weather(city, http_get=http_get)
    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data
