"""Generates script.txt: a Korean narration draft covering the extended
(15-day) forecast (phase 1.5) - 이번주/다음주(맑은 날 묶음 + 비 오는 날 묶음) +
주말/공휴일 하이라이트 + 여행 팁.

Reads `weather["periods"]` (weather.py:_build_periods) for all of this;
`weather["temperature"]`/`weather["precipitation"]` (the original near-term
block) still drive `_travel_tip()`, unchanged from the original POC 01
version. Output is a single narration block (no section headers) meant to be
read aloud / fed to TTS.

Sentence structure per week: rather than narrating day-groups in chronological
order (which reads as a repetitive "무난해요 ... 비가 와요 ... 무난해요 ..."
list for weeks with multiple alternating runs), all of a week's clear-day
ranges are named together in one clause and all its rain-day ranges in
another - confirmed with the user as a readability fix over the chronological
version.

TTS-reading fixes (from listening to real output, 2026-09-01):
  - Dates must be spelled out ("9월 1일"), never "9/1" - Typecast reads a
    bare digit/slash/digit as a fraction ("구분의 일"), not a date.
  - A 2-day range reads as "월요일과 화요일" (조사로 연결), not "월~화요일" -
    a bare tilde between weekday names doesn't read naturally either.
  - The rain-advisory line must not repeat verbatim within one script (a
    single script mentions rain 2-4 times: this_week/next_week/each
    highlight) - `_rain_advisory()` now rotates through a small pool per
    intensity tier, tracking what's already been used via the `used`
    parameter threaded through one generate_script() call. This is a
    starter version of the full phrase bank the user asked to build later
    (~10 variants per tier, plus temperature-band and 태풍 pools) - same
    tier boundaries, so swapping in the bigger pools later is a drop-in
    change to _RAIN_ADVISORY_POOLS.
"""

from __future__ import annotations

import random
from datetime import date
from typing import Any, Optional

from .config import CITY_COORDS

_TARGET_MIN_CHARS = 700
_TARGET_MAX_CHARS = 950

_RAIN_ADVISORY_POOLS: dict[str, list[str]] = {
    "light": [
        "우산 없이도 크게 무리는 없는 정도예요.",
        "가볍게 스치는 비라 일정에 큰 영향은 없을 것 같아요.",
        "우산은 챙기시되 편하게 다니셔도 괜찮은 수준이에요.",
    ],
    "moderate": [
        "우산은 꼭 챙기시는 게 좋겠어요.",
        "우비나 튼튼한 우산을 준비하시는 걸 추천해요.",
        "비 소식이 있는 만큼 이동 시간을 여유 있게 잡아두세요.",
    ],
    "heavy": [
        "야외 일정보다는 실내 위주로 계획해보시는 게 좋을 거예요.",
        "많은 비가 예상되니 실내 관광지 위주로 동선을 짜보세요.",
        "궂은 날씨가 예상되는 만큼 야외 활동은 최소화하시는 게 안전해요.",
    ],
}


def _rain_advisory_tier(avg_mm: float) -> str:
    if avg_mm < 2:
        return "light"
    if avg_mm < 4:
        return "moderate"
    return "heavy"


def _rain_advisory(avg_mm: float, used: set[str]) -> str:
    """Pick a not-yet-used advisory line for this intensity tier (falls back
    to reusing the pool once it's exhausted, rather than raising)."""
    pool = _RAIN_ADVISORY_POOLS[_rain_advisory_tier(avg_mm)]
    candidates = [p for p in pool if p not in used] or pool
    choice = random.choice(candidates)
    used.add(choice)
    return choice


def _has_batchim(word: str) -> bool:
    """True if `word`'s last syllable has a 받침 (batchim), for 을/를, 은/는,
    로/으로 particle selection - needed because place names come from live
    API data, not fixed strings, so the correct particle can't be
    hardcoded (found via a real "맛집로는"/'"스시 다이"을' bug, 2026-09-01).
    Non-Hangul last characters (Latin letters, digits) are treated as
    no-batchim."""
    if not word:
        return False
    code = ord(word[-1])
    if not (0xAC00 <= code <= 0xD7A3):
        return False
    return (code - 0xAC00) % 28 != 0


def _eul_reul(word: str) -> str:
    return "을" if _has_batchim(word) else "를"


def _eun_neun(word: str) -> str:
    return "은" if _has_batchim(word) else "는"


def _ro_euro(word: str) -> str:
    """로/으로: batchim present -> 으로, except a ㄹ batchim, which
    irregularly still takes 로 (e.g. "서울로", not "서울으로")."""
    if not word:
        return "로"
    code = ord(word[-1])
    if not (0xAC00 <= code <= 0xD7A3):
        return "로"
    final_index = (code - 0xAC00) % 28
    return "로" if final_index in (0, 8) else "으로"


def _kr_date(date_str: str) -> str:
    """'2026-09-05' -> '9월 5일'. Never abbreviate to '9/5' - TTS reads a
    bare digit/slash/digit as a fraction, not a date."""
    _, m, d = date_str.split("-")
    return f"{int(m)}월 {int(d)}일"


def _kr_date_range(start: str, end: str) -> str:
    if start == end:
        return _kr_date(start)
    sy, sm, sd = start.split("-")
    ey, em, ed = end.split("-")
    if sm == em:
        return f"{int(sm)}월 {int(sd)}일부터 {int(ed)}일까지"
    return f"{_kr_date(start)}부터 {_kr_date(end)}까지"


def _kr_weekday_range(weekday_start: str, weekday_end: str, day_count: int) -> str:
    """1일: '월요일'. 2일: '월요일과 화요일' (조사 연결 - '요일'은 항상 받침
    'ㄹ'로 끝나서 무슨 요일이든 예외 없이 '~과'). 3일 이상: '월요일부터
    목요일까지'. A bare '월~화요일' reads awkwardly, so this is always spelled
    out."""
    if weekday_start == weekday_end:
        return f"{weekday_start}요일"
    if day_count == 2:
        return f"{weekday_start}요일과 {weekday_end}요일"
    return f"{weekday_start}요일부터 {weekday_end}요일까지"


def _travel_tip(weather: dict[str, Any]) -> str:
    rain_hours = weather["precipitation"]["hours_with_rain"]
    max_prob = weather["precipitation"]["max_probability_pct"] or 0
    if rain_hours >= 6 or max_prob >= 60:
        return "우산은 필수로 챙기세요."
    if weather["temperature"]["max"] and weather["temperature"]["max"] >= 30:
        return "낮 시간대는 더위 대비가 필요해요."
    return "가벼운 겉옷 하나면 충분해요."


def _range_phrase(group: dict[str, Any]) -> str:
    day_count = (date.fromisoformat(group["date_end"]) - date.fromisoformat(group["date_start"])).days + 1
    weekday_part = _kr_weekday_range(group["weekday_start"], group["weekday_end"], day_count)
    date_part = _kr_date_range(group["date_start"], group["date_end"])
    return f"{weekday_part}({date_part})"


def _week_sentence(week: dict[str, Any], week_label: str, used_advisories: set[str]) -> str:
    groups = week["day_groups"]
    clear_groups = [g for g in groups if g["label"] == "맑음"]
    rain_groups = [g for g in groups if g["label"] == "비"]

    clauses = []
    if clear_groups:
        ranges = ", ".join(_range_phrase(g) for g in clear_groups)
        last_date = _kr_date_range(clear_groups[-1]["date_start"], clear_groups[-1]["date_end"])
        clauses.append(f"{ranges}{_eun_neun(last_date)} 맑거나 대체로 무난해서 여행하기 좋을 것으로 보여요.")
    if rain_groups:
        ranges = ", ".join(_range_phrase(g) for g in rain_groups)
        last_date = _kr_date_range(rain_groups[-1]["date_start"], rain_groups[-1]["date_end"])
        avg_mm = sum(g["precipitation_mm_avg"] for g in rain_groups) / len(rain_groups)
        clauses.append(
            f"{ranges}{_eun_neun(last_date)} 비 소식이 있는데, 강수량은 평균 {avg_mm:.0f}mm 정도로 예보돼 있어요. "
            f"{_rain_advisory(avg_mm, used_advisories)}"
        )

    body = " ".join(clauses)
    return f"{week_label}는 기온이 {week['temp_min']:.0f}도에서 {week['temp_max']:.0f}도 사이를 오르내리는데, {body}"


def _highlight_sentence(highlight: dict[str, Any], used_advisories: set[str]) -> str:
    date_range = _kr_date_range(highlight["date_start"], highlight["date_end"])
    if highlight["rain_days"] > 0:
        weather_note = (
            f"강수량은 평균 {highlight['precipitation_mm_avg']:.0f}mm 정도로 예보돼 있어요. "
            f"{_rain_advisory(highlight['precipitation_mm_avg'], used_advisories)}"
        )
    else:
        weather_note = "대체로 맑을 전망이에요."
    return (
        f"{highlight['label']}({date_range}){_eun_neun(date_range)} 기온 {highlight['temp_min']:.0f}도에서 "
        f"{highlight['temp_max']:.0f}도, {weather_note}"
    )


def _place_mention(place: dict[str, Any], category_label: str) -> str:
    """place: a Google Places API (New) searchText result - see attractions.py.
    Only aggregate stats (rating/review count) are used, never review text -
    per user decision (2026-09-01 chat), to avoid the copyright/ToS issues
    flagged for scraping review sites."""
    name = place["displayName"]["text"]
    rating = place.get("rating")
    count = place.get("userRatingCount")
    return (
        f"{category_label}{_ro_euro(category_label)}는 \"{name}\"{_eul_reul(name)} 추천해요. "
        f"평점 {rating:.1f}점에 리뷰 {count:,}개가 넘는 곳이에요."
    )


def _recommendation_sentence(recommendations: Optional[dict[str, Any]], month: int, city_label: str) -> str:
    if not recommendations:
        return ""
    restaurant, attraction = recommendations.get("restaurant"), recommendations.get("attraction")
    if not restaurant and not attraction:
        return ""
    mentions = []
    if restaurant:
        mentions.append(_place_mention(restaurant, "맛집"))
    if attraction:
        mentions.append(_place_mention(attraction, "관광지"))
    return f"{month}월에 {city_label}를 가신다면, " + " ".join(mentions)


def generate_script(weather: dict[str, Any], recommendations: Optional[dict[str, Any]] = None) -> str:
    city = weather["city"]
    label = CITY_COORDS[city].windy_label if city in CITY_COORDS else city
    periods = weather["periods"]
    tip = _travel_tip(weather)
    used_advisories: set[str] = set()
    month = int(periods["this_week"]["date_start"].split("-")[1])

    parts = [
        f"{label} 여행을 준비하고 계신가요? 오늘부터 앞으로 2주간의 날씨를 미리 알려드릴게요.",
        _week_sentence(periods["this_week"], "이번 한 주", used_advisories),
        _week_sentence(periods["next_week"], "다음 한 주", used_advisories),
        *[_highlight_sentence(h, used_advisories) for h in periods["highlights"]],
        _recommendation_sentence(recommendations, month, label),
        f"여행 일정을 잡으실 때 참고하시고, {tip}",
    ]
    script = " ".join(p for p in parts if p)

    # Keep the draft inside the target range where possible without changing
    # meaning; for POC-level content we just clamp a trailing filler sentence
    # on and trim on the (rare) overflow case.
    if len(script) < _TARGET_MIN_CHARS:
        script += " 즐겁고 안전한 여행 되시길 바랄게요."
    if len(script) > _TARGET_MAX_CHARS:
        script = script[: _TARGET_MAX_CHARS - 1].rstrip() + "."

    return script


def write_script_txt(weather: dict[str, Any], out_path, recommendations: Optional[dict[str, Any]] = None) -> str:
    text = generate_script(weather, recommendations)
    out_path.write_text(text, encoding="utf-8")
    return text
