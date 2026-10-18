from weather_studio.shotlist import generate_shotlist

_RAINY_WEATHER = {
    "city": "Tokyo",
    "temperature": {"min": 24.0, "max": 31.0},
    "condition_summary": "뇌우",
    "precipitation": {"hours_with_rain": 8, "max_probability_pct": 75},
}

_CLEAR_WEATHER = {
    "city": "Tokyo",
    "temperature": {"min": 20.0, "max": 26.0},
    "condition_summary": "맑음",
    "precipitation": {"hours_with_rain": 0, "max_probability_pct": 5},
}

_REQUIRED_SCENE_FIELDS = {
    "scene_id", "description", "duration_sec", "source_type",
    "location", "weather_condition", "time_of_day", "travel_score",
}


def test_shotlist_scene_schema_matches_spec_section_8():
    data = generate_shotlist(_RAINY_WEATHER, "some script")
    assert "scenes" in data and len(data["scenes"]) >= 1
    for scene in data["scenes"]:
        assert _REQUIRED_SCENE_FIELDS.issubset(scene.keys())
        assert scene["source_type"] in {"windy", "stock", "ai", "map"}
        assert 0 <= scene["travel_score"] <= 100


def test_shotlist_includes_one_windy_scene_for_precipitation_layer():
    data = generate_shotlist(_RAINY_WEATHER, "some script")
    windy_scenes = [s for s in data["scenes"] if s["source_type"] == "windy"]
    assert len(windy_scenes) == 1


def test_ai_director_reflects_rainy_vs_clear_weather():
    rainy = generate_shotlist(_RAINY_WEATHER, "s")
    clear = generate_shotlist(_CLEAR_WEATHER, "s")

    rainy_ai_scene = next(s for s in rainy["scenes"] if s["source_type"] == "ai")
    clear_ai_scene = next(s for s in clear["scenes"] if s["source_type"] == "ai")

    assert "rainy" in rainy_ai_scene["description"].lower()
    assert rainy_ai_scene["weather_condition"] == "rain"
    assert clear_ai_scene["weather_condition"] == "clear"

    # rain lowers travel_score on scenes that penalize it
    rainy_stock = next(s for s in rainy["scenes"] if s["source_type"] == "stock")
    clear_stock = next(s for s in clear["scenes"] if s["source_type"] == "stock")
    assert rainy_stock["travel_score"] < clear_stock["travel_score"]


def test_total_duration_is_sum_of_scenes():
    data = generate_shotlist(_CLEAR_WEATHER, "s")
    assert data["total_duration_sec"] == sum(s["duration_sec"] for s in data["scenes"])


_WEATHER_WITH_PERIODS = {
    **_RAINY_WEATHER,
    "periods": {
        "this_week": {"temp_max": 30.0, "rain_days": 3},
        "next_week": {"temp_max": 28.0, "rain_days": 0},
        "highlights": [
            {"label": "이번 주말", "date_start": "2026-09-05", "date_end": "2026-09-06", "temp_max": 27.0, "rain_days": 2},
            {"label": "추석 연휴", "date_start": "2026-09-24", "date_end": "2026-09-26", "temp_max": 24.0, "rain_days": 0},
        ],
    },
}


def test_shotlist_adds_period_scenes_when_periods_present():
    data = generate_shotlist(_WEATHER_WITH_PERIODS, "some script")
    scene_ids = [s["scene_id"] for s in data["scenes"]]

    # original 4 scenes still present, in their original relative order,
    # with the closing scene now last (after the new period scenes)
    assert scene_ids[0] == "scene_01"
    assert scene_ids[1] == "scene_02"
    assert scene_ids[2] == "scene_03"
    assert scene_ids[-1] == "scene_closing"

    assert "scene_this_week" in scene_ids
    assert "scene_next_week" in scene_ids
    highlight_scenes = [s for s in data["scenes"] if s["scene_id"].startswith("scene_highlight_")]
    assert len(highlight_scenes) == 2
    assert any("추석 연휴" in s["description"] for s in highlight_scenes)

    # still exactly one windy scene and one ai scene, per AI_DIRECTOR rules
    assert len([s for s in data["scenes"] if s["source_type"] == "windy"]) == 1
    assert len([s for s in data["scenes"] if s["source_type"] == "ai"]) == 1


def test_shotlist_without_periods_key_still_produces_original_4_scenes():
    # backward-compat: a weather dict without "periods" (e.g. a minimal test
    # fixture) shouldn't crash - it should just skip the new scenes.
    data = generate_shotlist(_RAINY_WEATHER, "some script")
    assert len(data["scenes"]) == 4
