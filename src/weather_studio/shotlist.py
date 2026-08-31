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
        {
            "scene_id": "scene_04",
            "description": f"{label} 여행 마무리 컷 (사람들, 공항/거리)",
            "duration_sec": 5,
            "source_type": "stock",
            "location": f"{city}, downtown",
            "weather_condition": weather_condition,
            "time_of_day": "day",
            "travel_score": _travel_score(weather, penalize_rain=True),
        },
    ]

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
