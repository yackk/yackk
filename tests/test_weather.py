import json

import httpx
import pytest

from weather_studio.weather import fetch_weather


def _fake_open_meteo_response(*args, **kwargs):
    hours = 48
    payload = {
        "hourly": {
            "time": [f"2026-08-22T{h % 24:02d}:00" for h in range(hours)],
            "temperature_2m": [25.0 + (h % 5) for h in range(hours)],
            "precipitation": [0.0 if h % 4 else 2.0 for h in range(hours)],
            "precipitation_probability": [10 if h % 4 else 70 for h in range(hours)],
            "weather_code": [1 if h % 4 else 61 for h in range(hours)],
            "wind_speed_10m": [10.0 + (h % 3) for h in range(hours)],
            "wind_direction_10m": [180 for _ in range(hours)],
        }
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


def test_fetch_weather_falls_back_offline_on_network_error():
    def _raise(*args, **kwargs):
        raise httpx.ConnectError("blocked by egress policy", request=httpx.Request("GET", "https://api.open-meteo.com/v1/forecast"))

    data = fetch_weather("Tokyo", http_get=_raise)

    assert data["city"] == "Tokyo"
    assert data["data_source"] == "offline_fallback"
    assert "hourly" in data and len(data["hourly"]) > 0


def test_fetch_weather_unknown_city_raises():
    with pytest.raises(ValueError):
        fetch_weather("Atlantis")
