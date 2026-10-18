"""Static configuration for the POC 01 pipeline."""

from dataclasses import dataclass


@dataclass(frozen=True)
class CityLocation:
    name: str
    lat: float
    lon: float
    timezone: str
    windy_label: str  # human-readable label used in generated prompts/scripts


# POC 01 only needs Tokyo, but keeping this as a small lookup table (rather than
# hardcoding coordinates inline) is what lets us add a second city later without
# touching pipeline logic.
CITY_COORDS: dict[str, CityLocation] = {
    "Tokyo": CityLocation(name="Tokyo", lat=35.6762, lon=139.6503, timezone="Asia/Tokyo", windy_label="도쿄"),
}

FORECAST_HOURS = 48

# Phase 1.5: extended forecast range (이번주/다음주/주말·연휴 콘텐츠). Open-Meteo
# supports forecast_days up to 16; 15 comfortably covers "this week" + "next
# week" as rolling 7-day windows (see weather.py:_build_periods).
FORECAST_DAYS_EXTENDED = 15

# 2026 Korean public holidays (관공서의 공휴일에 관한 규정 기준), used to flag
# 연휴 in the extended forecast. Verified 2026-09-01 against a public holiday
# calendar and cross-checked weekdays/substitute-holiday placement with
# `datetime`. Deliberately excludes 노동절(근로자의 날) and 제헌절 - neither is
# an official 공휴일 (근로기준법 vs 관공서 휴무일; 제헌절 lost 공휴일 status in
# 2008) - and includes the 2026 지방선거일, an officially designated one-off
# public holiday. Hardcoded per user decision; revisit for future years or
# swap for a holiday API if this needs to run past 2026.
KR_HOLIDAYS_2026: dict[str, str] = {
    "2026-01-01": "신정",
    "2026-02-16": "설날 연휴",
    "2026-02-17": "설날",
    "2026-02-18": "설날 연휴",
    "2026-03-01": "삼일절",
    "2026-03-02": "삼일절 대체공휴일",
    "2026-05-05": "어린이날",
    "2026-05-24": "부처님오신날",
    "2026-05-25": "부처님오신날 대체공휴일",
    "2026-06-03": "전국동시지방선거일",
    "2026-06-06": "현충일",
    "2026-08-15": "광복절",
    "2026-08-17": "광복절 대체공휴일",
    "2026-09-24": "추석 연휴",
    "2026-09-25": "추석",
    "2026-09-26": "추석 연휴",
    "2026-10-03": "개천절",
    "2026-10-05": "개천절 대체공휴일",
    "2026-10-09": "한글날",
    "2026-12-25": "기독탄신일",
}

# Chromium shipped in this dev environment. Production deployments should just
# rely on `playwright install chromium` instead; this is only used as a
# fallback when that isn't found (see windy_capture.py).
LOCAL_CHROMIUM_PATH = "/opt/pw-browsers/chromium"
