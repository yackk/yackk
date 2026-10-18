import json
from datetime import date, timedelta

import httpx
import pytest

from weather_studio.weather import fetch_weather


def _fake_open_meteo_response(*args, **kwargs):
    hours = 48
    days = 15
    start = date(2026, 8, 22)
    payload = {
        "hourly": {
            "time": [f"2026-08-22T{h % 24:02d}:00" for h in range(hours)],
            "temperature_2m": [25.0 + (h % 5) for h in range(hours)],
            "precipitation": [0.0 if h % 4 else 2.0 for h in range(hours)],
            "precipitation_probability": [10 if h % 4 else 70 for h in range(hours)],
            "weather_code": [1 if h % 4 else 61 for h in range(hours)],
            "wind_speed_10m": [10.0 + (h % 3) for h in range(hours)],
            "wind_direction_10m": [180 for _ in range(hours)],
        },
        "daily": {
            "time": [(start + timedelta(days=d)).isoformat() for d in range(days)],
            "weather_code": [1 if d % 3 else 61 for d in range(days)],
            "temperature_2m_max": [28.0 + (d % 4) for d in range(days)],
            "temperature_2m_min": [22.0 + (d % 3) for d in range(days)],
            "precipitation_sum": [0.0 if d % 3 else 8.0 for d in range(days)],
            "precipitation_probability_max": [15 if d % 3 else 75 for d in range(days)],
            "wind_speed_10m_max": [15.0 + (d % 5) for d in range(days)],
        },
    }
    return httpx.Response(200, json=payload, request=httpx.Request("GET", "https://api.open-meteo.com/v1/forecast"))


def test_fetch_weather_live_success_parses_expected_fields():
    data = fetch_weather("Tokyo", http_get=_fake_open_meteo_response)

    assert data["city"] == "Tokyo"
    assert data["data_source"] == "open-meteo (live)"
    assert data["forecast_range"]["hours"] == 48
    assert data["temperature"]["min"] <= data["temperature"]["max"]
    assert data["precipitation"]["hours_with_rain"] == 12  # every 4th hour has rain
    assert data["condition_summary"]  # non-empty
    assert len(data["hourly"]) == 48
    # round-trip through json to make sure it's actually serializable
    json.dumps(data, ensure_ascii=False)


def test_fetch_weather_live_includes_extended_daily_and_periods():
    data = fetch_weather("Tokyo", http_get=_fake_open_meteo_response)

    assert len(data["daily"]) == 15
    first_day = data["daily"][0]
    assert first_day["date"] == "2026-08-22"
    assert first_day["weekday_kr"] in "월화수목금토일"
    assert isinstance(first_day["is_weekend"], bool)

    periods = data["periods"]
    assert set(periods.keys()) == {"this_week", "next_week", "highlights"}
    assert periods["this_week"]["temp_min"] <= periods["this_week"]["temp_max"]
    assert "day_groups" in periods["this_week"]
    assert "day_groups" in periods["next_week"]
    # fake payload's 15 days always include at least one weekend
    assert any(h["holiday_name"] is None for h in periods["highlights"]) or periods["highlights"]


def test_fetch_weather_falls_back_offline_on_network_error():
    def _raise(*args, **kwargs):
        raise httpx.ConnectError("blocked by egress policy", request=httpx.Request("GET", "https://api.open-meteo.com/v1/forecast"))

    data = fetch_weather("Tokyo", http_get=_raise)

    assert data["city"] == "Tokyo"
    assert data["data_source"] == "offline_fallback"
    assert "hourly" in data and len(data["hourly"]) > 0
    # phase 1.5: offline fallback runs through the same _build_periods() as
    # the live path, so the schema is identical either way
    assert len(data["daily"]) == 15
    assert set(data["periods"].keys()) == {"this_week", "next_week", "highlights"}


def test_fetch_weather_unknown_city_raises():
    with pytest.raises(ValueError):
        fetch_weather("Atlantis")


def test_build_daily_flags_kr_holidays():
    from weather_studio.weather import _build_daily

    payload = {
        "daily": {
            "time": ["2025-12-31", "2026-01-01", "2026-01-02"],
            "weather_code": [1, 1, 1],
            "temperature_2m_max": [5.0, 4.0, 6.0],
            "temperature_2m_min": [-2.0, -3.0, -1.0],
            "precipitation_sum": [0.0, 0.0, 0.0],
            "precipitation_probability_max": [10, 10, 10],
            "wind_speed_10m_max": [10.0, 10.0, 10.0],
        }
    }
    daily = _build_daily(payload)

    assert daily[0]["is_holiday"] is False
    assert daily[1]["is_holiday"] is True
    assert daily[1]["holiday_name"] == "신정"
    assert daily[2]["is_holiday"] is False
