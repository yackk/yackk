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
    highlight) - `_rain_advisory()` rotates through a pool per intensity
    tier, tracking what's already been used via the `used` parameter
    threaded through one generate_script() call.

Phrase bank (user request, 2026-09-01; filled in installments 2026-10-02,
10 variants each unless noted - all driven by the near-term weather block,
each pool independently rotated per script via a shared `used` set so one
narration never repeats a line even when a tier is mentioned more than once):
  - _RAIN_ADVISORY_POOLS: 0-2mm / 2-4mm / 4mm+ tiers, picked by
    _rain_advisory_tier() from precipitation data.
  - _TEMP_ADVISORY_POOLS: all six requested bands (25/27/29/30/33/35도),
    picked by _temp_advisory_tier() from `temperature.max`.
  - _COLD_ADVISORY_POOL: one 한파 tier (<5도), picked from `temperature.min`
    - GPT/PD review 2026-10-02 (응답대상:2026-10-02 14:30): implement this,
      since it's a real threshold on real forecast data.
  - 태풍 (typhoon): intentionally NOT implemented. Same review: the near-term
    weather data has no typhoon-specific signal (WMO weather_code 95/96/99
    is thunderstorm/hail, not typhoon), and approximating "typhoon" from
    wind+weather_code risked mislabeling an ordinary storm - left for a
    future explicit typhoon data source rather than guessed at here.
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
        "강수량은 1mm 안팎으로 예보돼 있어서 우산 없이도 크게 무리는 없을 정도예요.",
        "비가 살짝 스칠 정도라 야외 일정 그대로 진행하셔도 괜찮아요.",
        "강수량 2mm 미만으로, 지나가는 비 정도로 보시면 돼요.",
        "흐리다가 잠깐 빗방울이 떨어지는 수준이라 큰 영향은 없을 것 같아요.",
        "우산보다는 가벼운 겉옷 하나면 충분한 정도예요.",
        "살짝 흐려지는 정도라 여행 일정은 그대로 가셔도 좋아요.",
        "이 정도 비라면 우산을 안 챙기셔도 크게 아쉽지 않을 거예요.",
    ],
    "moderate": [
        "우산은 꼭 챙기시는 게 좋겠어요.",
        "우비나 튼튼한 우산을 준비하시는 걸 추천해요.",
        "비 소식이 있는 만큼 이동 시간을 여유 있게 잡아두세요.",
        "어느 정도 비가 올 수 있어서 우산은 필수로 챙기시는 게 좋아요.",
        "신발이 젖을 수 있으니 방수 되는 신발이면 더 편하실 거예요.",
        "야외 일정과 실내 일정을 적절히 섞어서 계획하시면 좋겠어요.",
        "우산 하나로는 아쉬울 수 있어 우비도 함께 챙기시면 든든해요.",
        "비가 오락가락할 수 있으니 접이식 우산을 가방에 넣어두세요.",
        "걷는 일정이 많다면 우산보다 우비가 더 편하실 수 있어요.",
        "적당히 비가 오는 날씨라 사진 찍기에도 운치 있는 분위기가 될 것 같아요.",
    ],
    "heavy": [
        "야외 일정보다는 실내 위주로 계획해보시는 게 좋을 거예요.",
        "많은 비가 예상되니 실내 관광지 위주로 동선을 짜보세요.",
        "궂은 날씨가 예상되는 만큼 야외 활동은 최소화하시는 게 안전해요.",
        "강수량이 많은 편이라 야외 사진 스팟은 다른 날로 미루시는 게 나을 수도 있어요.",
        "비가 꽤 세게 내릴 전망이라 신발이 젖을 걸 대비해서 여벌 양말도 챙기시면 좋아요.",
        "시간당 강수량이 제법 되는 만큼, 이 시간대엔 실내 관광지를 미리 알아두시면 좋을 것 같아요.",
        "꽤 굵은 비가 예보돼 있어서 이동할 땐 튼튼한 우산이나 우비를 챙기시는 걸 추천해요.",
        "거센 빗줄기가 예상되니 야외 일정은 짧게, 실내 휴식 시간을 넉넉히 두세요.",
        "도로가 미끄러울 수 있으니 이동하실 땐 평소보다 여유 있게 움직이세요.",
        "많은 비로 시야 확보가 어려울 수 있어 장거리 이동은 자제하시는 게 좋아요.",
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


# Temperature-band phrase bank, phrase bank installments 2-3 (2026-10-02).
# Bands ordered highest-first; _temp_advisory_tier() returns the highest
# threshold `temp_c` clears. All six requested bands are now filled; 태풍/
# 한파 pools are still pending a trigger-condition design (near-term weather
# has no typhoon-specific signal - weather_code 95/96/99 is thunderstorm/
# hail, not typhoon - and no cold-snap band was in the original 6-band
# request, so both need a decision before they can be wired up).
_TEMP_BAND_THRESHOLDS: list[tuple[float, str]] = [
    (35, "t35"),
    (33, "t33"),
    (30, "t30"),
    (29, "t29"),
    (27, "t27"),
    (25, "t25"),
]

_TEMP_ADVISORY_POOLS: dict[str, list[str]] = {
    "t30": [
        "낮 기온이 30도를 넘어서는 만큼, 생수와 함께 다니시고 그늘 위주로 동선을 짜시면 좋아요.",
        "한낮엔 꽤 더울 전망이라 야외 일정은 오전이나 늦은 오후로 옮기시는 걸 추천해요.",
        "30도를 웃도는 더위라 통풍 잘 되는 옷차림이 여행을 훨씬 편하게 해줄 거예요.",
        "더위가 만만치 않은 날이라 실내 쇼핑몰이나 미술관 같은 코스도 함께 준비해두시면 좋아요.",
        "기온이 꽤 오르는 날이니 자외선 차단제는 필수로 챙기세요.",
        "낮에는 땀이 많이 날 수 있으니 여벌 옷을 챙기시면 편해요.",
        "더운 날씨가 예상되니 물을 충분히 드시면서 다니세요.",
        "그늘막이나 양산을 챙기시면 한낮 더위를 피하는 데 도움이 될 거예요.",
        "30도 안팎의 더위라 아이스크림이나 시원한 음료를 즐기기 좋은 날씨예요.",
        "열대야가 이어질 수 있으니 숙소는 냉방이 잘 되는 곳으로 고르시면 좋아요.",
    ],
    "t33": [
        "기온이 33도를 넘는 폭염 수준이라 한낮 야외 활동은 최대한 피하시는 게 좋아요.",
        "무더위가 심한 날이라 오전 일찍이나 해 진 뒤로 일정을 옮기시는 걸 추천해요.",
        "체감온도가 더 높게 느껴질 수 있어서 틈틈이 그늘에서 쉬어가세요.",
        "폭염 수준의 더위라 어린이나 어르신과 함께라면 특히 더 주의하셔야 해요.",
        "땀을 많이 흘리는 날씨이니 수분과 염분을 함께 챙기시는 게 좋아요.",
        "뜨거운 햇볕이 이어질 전망이라 모자와 선글라스는 꼭 챙기세요.",
        "실외보다는 에어컨이 나오는 실내 위주로 일정을 짜시는 걸 권해드려요.",
        "한낮 기온이 매우 높으니 장시간 야외 이동은 피하시는 게 안전해요.",
        "더위가 심한 만큼 시원한 실내 명소를 미리 알아두시면 유용할 거예요.",
        "이 정도 더위에서는 무리한 일정보다 여유 있는 동선이 훨씬 안전해요.",
    ],
    "t35": [
        "기온이 35도를 넘는 극심한 폭염이라 야외 활동은 최대한 자제하시는 게 안전해요.",
        "한낮 외출은 위험할 수 있으니 실내 위주로 일정을 완전히 바꾸시는 걸 추천해요.",
        "온열질환 위험이 높은 날씨라 장시간 야외 이동은 피하셔야 해요.",
        "폭염특보급 더위라 물과 그늘, 휴식을 틈틈이 챙기셔야 해요.",
        "이런 날씨엔 냉방이 되는 실내 공간에서 머무는 시간을 늘리시는 게 좋아요.",
        "어린이, 어르신, 반려동물과 함께라면 외출 자체를 최소화하시는 게 안전해요.",
        "체감온도는 이보다 더 높게 느껴질 수 있으니 각별히 주의하세요.",
        "뜨거운 햇볕 아래 장시간 노출은 피하시고 자주 그늘로 이동하세요.",
        "극한 더위가 예상되니 야외 일정은 과감히 취소하거나 미루시는 걸 권해드려요.",
        "이 정도 폭염에서는 실내 여행지 위주로 하루를 보내시는 게 가장 안전해요.",
    ],
    "t29": [
        "기온이 29도까지 오르는 더운 날씨라 가벼운 옷차림을 추천해요.",
        "낮 시간대엔 꽤 더울 수 있으니 물을 충분히 챙기세요.",
        "30도에 근접한 더위라 그늘 위주로 동선을 짜시면 좋아요.",
        "한낮 외출 시에는 양산이나 모자가 도움이 될 거예요.",
        "더위가 느껴지는 날씨이니 통풍 잘 되는 옷차림을 추천해요.",
        "야외 활동은 오전이나 저녁 시간을 활용하시면 더 쾌적해요.",
        "땀이 많이 날 수 있는 기온이라 여벌 옷을 챙기면 편해요.",
        "거의 한여름 날씨에 가까우니 수분 보충을 자주 해주세요.",
        "시원한 음료나 실내 휴식 공간을 미리 알아두시면 좋아요.",
        "29도 안팎의 더위라 자외선 차단제를 꼭 챙기세요.",
    ],
    "t27": [
        "기온이 27도 정도로 따뜻해서 가벼운 옷차림이면 충분해요.",
        "낮에는 조금 더울 수 있으니 통풍 잘 되는 옷을 추천해요.",
        "활동하기 좋은 기온이지만 한낮엔 물을 챙기시면 좋아요.",
        "27도 안팎이라 반팔 차림으로도 편하게 다니실 수 있어요.",
        "따뜻한 날씨라 야외 활동하기에 무리 없는 수준이에요.",
        "땀이 살짝 날 수 있는 기온이니 손수건 하나 챙기면 편해요.",
        "산책이나 관광하기에 부담 없는 온도예요.",
        "낮 기온이 올라가는 시간대엔 그늘을 찾아 쉬어가세요.",
        "가벼운 옷차림으로 하루 종일 다니기 좋은 날씨예요.",
        "27도 전후의 따뜻한 날씨라 아이스커피 한 잔이 생각나는 날이에요.",
    ],
    "t25": [
        "기온이 25도 안팎으로 걷기 좋은 날씨예요.",
        "선선하고 쾌적한 날씨라 야외 일정 잡기에 딱 좋아요.",
        "가볍게 걸치는 긴팔 하나면 충분할 정도로 포근해요.",
        "산책이나 야외 나들이하기 좋은 온도예요.",
        "아침저녁으로는 조금 선선할 수 있으니 얇은 겉옷 하나 챙기세요.",
        "활동하기 좋은 쾌적한 기온이 이어질 전망이에요.",
        "더위 걱정 없이 하루 종일 돌아다니기 좋은 날씨예요.",
        "25도 전후라 반팔이나 얇은 긴팔 모두 무난해요.",
        "날씨가 포근해서 사진 찍기에도 좋은 조건이에요.",
        "쾌적한 기온 덕분에 여행 일정을 넉넉하게 잡으셔도 좋아요.",
    ],
}

# 한파(cold-snap) pool - phrase bank installment 4 (2026-10-02), per GPT/PD
# review (응답대상:2026-10-02 14:30): implement only this, based on the
# near-term *minimum* temperature (unlike the heat bands above, which use
# the max) - keyed off real forecast data rather than a single loose
# threshold guess, and phrased without exaggeration (measured/practical, not
# alarmist). 태풍(typhoon) stays unimplemented: the near-term weather data
# has no typhoon-specific signal (weather_code 95/96/99 is thunderstorm/
# hail, not typhoon), and GPT flagged that approximating "typhoon" from
# wind+weather_code risks mislabeling an ordinary storm, undermining the
# content's credibility - left for a future, explicit typhoon data source.
_COLD_SNAP_THRESHOLD_C = 5.0

_COLD_ADVISORY_POOL: list[str] = [
    "아침저녁으로 쌀쌀한 날씨라 겉옷을 든든히 챙기시는 게 좋아요.",
    "기온이 낮아지는 날이니 목도리나 장갑 같은 방한용품을 준비하세요.",
    "체감온도가 더 낮게 느껴질 수 있어서 여러 겹 껴입는 걸 추천해요.",
    "쌀쌀한 날씨가 예상되니 두꺼운 외투 하나는 꼭 챙기시는 게 좋겠어요.",
    "이른 아침이나 밤 시간대는 꽤 춥게 느껴질 수 있어요.",
    "찬바람이 불 수 있으니 목이 따뜻한 옷차림을 추천해요.",
    "기온이 낮은 편이라 실내 위주 일정도 함께 준비해두시면 좋아요.",
    "손끝이 시릴 수 있는 날씨라 장갑을 챙기시면 한결 편하실 거예요.",
    "낮과 밤의 기온차가 클 수 있으니 여러 겹 겹쳐 입으시는 게 좋아요.",
    "추운 날씨가 예상되니 따뜻한 음료 한 잔이 여행에 활력을 더해줄 거예요.",
]


def _cold_advisory(temp_min_c: float, used: set[str]) -> Optional[str]:
    if temp_min_c >= _COLD_SNAP_THRESHOLD_C:
        return None
    candidates = [p for p in _COLD_ADVISORY_POOL if p not in used] or _COLD_ADVISORY_POOL
    choice = random.choice(candidates)
    used.add(choice)
    return choice


def _temp_advisory_tier(temp_c: float) -> str:
    for threshold, tier in _TEMP_BAND_THRESHOLDS:
        if temp_c >= threshold:
            return tier
    return "mild"


def _temp_advisory(temp_c: float, used: set[str]) -> Optional[str]:
    """Pick a not-yet-used line for temp_c's band, or None if that band's
    pool isn't filled yet (caller falls back to the older generic tip)."""
    pool = _TEMP_ADVISORY_POOLS.get(_temp_advisory_tier(temp_c))
    if not pool:
        return None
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


def _travel_tip(weather: dict[str, Any], used: Optional[set[str]] = None) -> str:
    used = used if used is not None else set()
    rain_hours = weather["precipitation"]["hours_with_rain"]
    max_prob = weather["precipitation"]["max_probability_pct"] or 0
    if rain_hours >= 6 or max_prob >= 60:
        return "우산은 필수로 챙기세요."
    temp_min = weather["temperature"].get("min")
    if temp_min is not None:
        cold_line = _cold_advisory(temp_min, used)
        if cold_line:
            return cold_line
    temp_max = weather["temperature"]["max"]
    if temp_max:
        temp_line = _temp_advisory(temp_max, used)
        if temp_line:
            return temp_line
        if temp_max >= 30:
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
    used_advisories: set[str] = set()
    tip = _travel_tip(weather, used_advisories)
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
