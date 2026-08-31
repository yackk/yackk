"""Generates script.txt: a ~120-160 character Korean narration draft.

Per spec section 7: 45-60s reading time, casual travel-info tone, must include
city name, timeframe ("이번 주말"), a headline weather summary, and one travel
tip line. Output is a single narration block (no section headers) meant to be
read aloud / fed to TTS in a later stage - this POC does not do TTS timing
validation, just length-range enforcement as a rough proxy.
"""

from __future__ import annotations

from typing import Any

from .config import CITY_COORDS

_TARGET_MIN_CHARS = 120
_TARGET_MAX_CHARS = 160


def _travel_tip(weather: dict[str, Any]) -> str:
    rain_hours = weather["precipitation"]["hours_with_rain"]
    max_prob = weather["precipitation"]["max_probability_pct"] or 0
    if rain_hours >= 6 or max_prob >= 60:
        return "우산은 필수로 챙기세요."
    if weather["temperature"]["max"] and weather["temperature"]["max"] >= 30:
        return "낮 시간대는 더위 대비가 필요해요."
    return "가벼운 겉옷 하나면 충분해요."


def generate_script(weather: dict[str, Any]) -> str:
    city = weather["city"]
    label = CITY_COORDS[city].windy_label if city in CITY_COORDS else city
    temp_min = weather["temperature"]["min"]
    temp_max = weather["temperature"]["max"]
    condition = weather["condition_summary"]
    rain_hours = weather["precipitation"]["hours_with_rain"]
    tip = _travel_tip(weather)

    script = (
        f"이번 주말 {label} 여행, 날씨 괜찮을까요? "
        f"48시간 예보 기준 기온은 {temp_min:.0f}도에서 {temp_max:.0f}도, 전체적으로 {condition} 날씨가 이어지고, "
        f"비 예보 시간은 {rain_hours}시간 정도예요. "
        f"{tip}"
    )

    # Keep the draft inside the target range where possible without changing
    # meaning; log-worthy in a real pipeline, but for POC 01 we just clamp a
    # trailing filler sentence on and trim on the (rare) overflow case.
    if len(script) < _TARGET_MIN_CHARS:
        script += " 짧은 주말 일정이라도 미리 날씨를 체크하고 떠나면 훨씬 여유로운 여행이 될 거예요."
    if len(script) > _TARGET_MAX_CHARS:
        script = script[: _TARGET_MAX_CHARS - 1].rstrip() + "."

    return script


def write_script_txt(weather: dict[str, Any], out_path) -> str:
    text = generate_script(weather)
    out_path.write_text(text, encoding="utf-8")
    return text
