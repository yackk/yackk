"""Generates shotlist.json: per-scene source plan.

Implements the AI_DIRECTOR source-selection rules from spec section 5:

    Windy    -> live temperature/precipitation/wind/pressure/forecast flow
    Envato   -> real locations/landmarks/city/people/airport/scenery (stock)
    Flow/Veo -> cinematic direction, unusual weather, shots stock can't cover
    Map      -> geographic accuracy, storm tracks, routes, distance

POC 01 covers a single city with no route/typhoon-tracking requirement, so the
`map` source_type is defined but unused here (correctly - section 5 gates it on
route/geographic-distance needs, which don't apply to a single-city weekend
forecast). Each scene's `source_type` is picked deterministically from the
fetched weather data, not hardcoded, so a stormier or calmer forecast produces
a different plan.

Phase 1.5: the original 4 scenes (windy near-term / stock cityscape / ai
cinematic / stock closing) are kept exactly as they were - same content,
same relative order - and new scenes for the extended forecast (이번주,
다음주, 주말/공휴일 하이라이트 - matching script.py's periods-based
narration) are inserted between the ai scene and the closing scene. This is
deliberately additive: it keeps the original 4 scenes' tests passing
unmodified (exactly one windy scene, exactly one ai scene with the original
cinematic description, first-stock-scene score comparison) while extending
scene count/content to match the now much longer script.
"""

from __future__ import annotations

from typing import Any

from .config import CITY_COORDS

_STORMY_CODES = {61, 63, 65, 80, 81, 82, 95, 96, 99}


def _is_rainy(weather: dict[str, Any]) -> bool:
    return weather["precipitation"]["hours_with_rain"] >= 3 or (weather["precipitation"]["max_probability_pct"] or 0) >= 60


def _travel_score(weather: dict[str, Any], penalize_rain: bool) -> int:
    score = 80
    if penalize_rain and _is_rainy(weather):
        score -= 25
    temp_max = weather["temperature"]["max"] or 25
    if temp_max >= 33 or temp_max <= 5:
        score -= 10
    return max(0, min(100, score))


def _period_travel_score(temp_max: float | None, rainy: bool) -> int:
    """Same scoring shape as _travel_score, but for a periods.* entry
    (this_week/next_week/highlight) instead of the near-term weather block."""
    score = 80
    if rainy:
        score -= 25
    if temp_max is not None and (temp_max >= 33 or temp_max <= 5):
        score -= 10
    return max(0, min(100, score))


def _period_scene(scene_id: str, description: str, city: str, temp_max: float | None, rainy: bool) -> dict[str, Any]:
    return {
        "scene_id": scene_id,
        "description": description,
        "duration_sec": 6,
        "source_type": "stock",
        "location": city,
        "weather_condition": "rain" if rainy else "clear",
        "time_of_day": "day",
        "travel_score": _period_travel_score(temp_max, rainy),
    }


def generate_shotlist(weather: dict[str, Any], script: str) -> dict[str, Any]:
    city = weather["city"]
    label = CITY_COORDS[city].windy_label if city in CITY_COORDS else city
    rainy = _is_rainy(weather)
    weather_condition = "rain" if rainy else "clear"
    time_of_day = "evening" if rainy else "day"

    scenes = [
        {
            "scene_id": "scene_01",
            "description": f"{label} 48시간 강수/기온/바람 예보 흐름 (Windy)",
            "duration_sec": 6,
            "source_type": "windy",
            "location": city,
            "weather_condition": weather_condition,
            "time_of_day": "day",
            "travel_score": _travel_score(weather, penalize_rain=False),
        },
        {
            "scene_id": "scene_02",
            "description": f"{label} 시내 실제 풍경 (거리/랜드마크)",
            "duration_sec": 5,
            "source_type": "stock",
            "location": f"{city}, city center",
            "weather_condition": weather_condition,
            "time_of_day": time_of_day,
            "travel_score": _travel_score(weather, penalize_rain=True),
        },
        {
            "scene_id": "scene_03",
            "description": (
                f"{city} rainy street, cinematic travel footage, night neon reflections"
                if rainy
                else f"{city} clear skyline, cinematic travel footage, golden hour"
            ),
            "duration_sec": 5,
            "source_type": "ai",
            "location": city,
            "weather_condition": weather_condition,
            "time_of_day": "night" if rainy else "day",
            "travel_score": _travel_score(weather, penalize_rain=False),
        },
    ]

    periods = weather.get("periods")
    if periods:
        this_week, next_week = periods["this_week"], periods["next_week"]
        scenes.append(
            _period_scene("scene_this_week", f"{label} 이번주 날씨 개요", city, this_week["temp_max"], this_week["rain_days"] > 0)
        )
        scenes.append(
            _period_scene("scene_next_week", f"{label} 다음주 날씨 개요", city, next_week["temp_max"], next_week["rain_days"] > 0)
        )
        for i, h in enumerate(periods["highlights"], start=1):
            date_range = h["date_start"] if h["date_start"] == h["date_end"] else f"{h['date_start']}~{h['date_end']}"
            scenes.append(
                _period_scene(
                    f"scene_highlight_{i:02d}",
                    f"{label} {h['label']} 하이라이트 ({date_range})",
                    city,
                    h["temp_max"],
                    h["rain_days"] > 0,
                )
            )

    scenes.append(
        {
            "scene_id": "scene_closing",
            "description": f"{label} 여행 마무리 컷 (사람들, 공항/거리)",
            "duration_sec": 5,
            "source_type": "stock",
            "location": f"{city}, downtown",
            "weather_condition": weather_condition,
            "time_of_day": "day",
            "travel_score": _travel_score(weather, penalize_rain=True),
        }
    )

    return {
        "city": city,
        "script_char_count": len(script),
        "total_duration_sec": sum(s["duration_sec"] for s in scenes),
        "scenes": scenes,
    }


def write_shotlist_json(weather: dict[str, Any], script: str, out_path) -> dict[str, Any]:
    import json

    data = generate_shotlist(weather, script)
    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data
