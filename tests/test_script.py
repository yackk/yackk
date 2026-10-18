from weather_studio.script import (
    _COLD_ADVISORY_POOL,
    _COLD_SNAP_THRESHOLD_C,
    _RAIN_ADVISORY_POOLS,
    _TEMP_ADVISORY_POOLS,
    _eul_reul,
    _eun_neun,
    _has_batchim,
    _rain_advisory_tier,
    _ro_euro,
    _temp_advisory_tier,
    _travel_tip,
    generate_script,
)

_RAINY_PERIODS = {
    "this_week": {
        "temp_min": 21.0, "temp_max": 30.0, "rain_days": 5,
        "date_start": "2026-09-01", "date_end": "2026-09-07",
        "day_groups": [
            {"label": "맑음", "weekday_start": "화", "weekday_end": "수", "date_start": "2026-09-01", "date_end": "2026-09-02", "precipitation_mm_avg": 0.0},
            {"label": "비", "weekday_start": "목", "weekday_end": "월", "date_start": "2026-09-03", "date_end": "2026-09-07", "precipitation_mm_avg": 6.5},
        ],
    },
    "next_week": {
        "temp_min": 20.0, "temp_max": 29.0, "rain_days": 3,
        "date_start": "2026-09-08", "date_end": "2026-09-14",
        "day_groups": [
            {"label": "비", "weekday_start": "화", "weekday_end": "목", "date_start": "2026-09-08", "date_end": "2026-09-10", "precipitation_mm_avg": 3.2},
            {"label": "맑음", "weekday_start": "금", "weekday_end": "월", "date_start": "2026-09-11", "date_end": "2026-09-14", "precipitation_mm_avg": 0.0},
        ],
    },
    "highlights": [
        {
            "label": "이번 주말", "holiday_name": None, "date_start": "2026-09-05", "date_end": "2026-09-06",
            "temp_min": 21.0, "temp_max": 27.0, "rain_days": 2, "precipitation_mm_avg": 8.0,
        },
        {
            "label": "다음 주말", "holiday_name": None, "date_start": "2026-09-12", "date_end": "2026-09-13",
            "temp_min": 22.0, "temp_max": 28.0, "rain_days": 0, "precipitation_mm_avg": 0.0,
        },
    ],
}

_CLEAR_PERIODS = {
    "this_week": {
        "temp_min": 18.0, "temp_max": 25.0, "rain_days": 0,
        "date_start": "2026-09-01", "date_end": "2026-09-07",
        "day_groups": [
            {"label": "맑음", "weekday_start": "화", "weekday_end": "월", "date_start": "2026-09-01", "date_end": "2026-09-07", "precipitation_mm_avg": 0.0},
        ],
    },
    "next_week": {
        "temp_min": 17.0, "temp_max": 24.0, "rain_days": 0,
        "date_start": "2026-09-08", "date_end": "2026-09-14",
        "day_groups": [
            {"label": "맑음", "weekday_start": "화", "weekday_end": "월", "date_start": "2026-09-08", "date_end": "2026-09-14", "precipitation_mm_avg": 0.0},
        ],
    },
    "highlights": [
        {
            "label": "이번 주말", "holiday_name": None, "date_start": "2026-09-05", "date_end": "2026-09-06",
            "temp_min": 19.0, "temp_max": 25.0, "rain_days": 0, "precipitation_mm_avg": 0.0,
        },
    ],
}

_RAINY_WEATHER = {
    "city": "Tokyo",
    "temperature": {"min": 24.0, "max": 31.0},
    "condition_summary": "뇌우",
    "precipitation": {"hours_with_rain": 8, "max_probability_pct": 75},
    "periods": _RAINY_PERIODS,
}

_CLEAR_WEATHER = {
    "city": "Tokyo",
    "temperature": {"min": 20.0, "max": 26.0},
    "condition_summary": "맑음",
    "precipitation": {"hours_with_rain": 0, "max_probability_pct": 5},
    "periods": _CLEAR_PERIODS,
}


def test_script_includes_required_elements():
    text = generate_script(_RAINY_WEATHER)
    assert "도쿄" in text  # city name (Korean label)
    assert "주말" in text  # timeframe (from highlights)
    assert "우산" in text  # travel tip triggered by rain


def test_script_length_within_target_range():
    for weather in (_RAINY_WEATHER, _CLEAR_WEATHER):
        text = generate_script(weather)
        assert 300 <= len(text) <= 1000, f"length {len(text)} out of range: {text!r}"


def test_script_tip_varies_by_condition():
    rainy_text = generate_script(_RAINY_WEATHER)
    clear_text = generate_script(_CLEAR_WEATHER)
    assert rainy_text != clear_text


def test_script_groups_rain_and_clear_days_separately():
    text = generate_script(_RAINY_WEATHER)
    # phase 1.5: this_week's clear range (화,수 - 2 days) and rain range
    # (목~월 - 5 days) should each be named once, not interleaved
    # chronologically, and spelled out (never a bare "화~수요일" tilde, which
    # doesn't read naturally in TTS)
    assert "화요일과 수요일" in text
    assert "목요일부터 월요일까지" in text
    assert "강수량" in text
    assert "~" not in text  # dates/weekdays are always spelled out, never tilde-ranges


def test_script_mentions_holiday_name_when_present():
    periods_with_holiday = {
        **_RAINY_PERIODS,
        "highlights": [
            {
                "label": "추석 연휴", "holiday_name": "추석 연휴", "date_start": "2026-09-24", "date_end": "2026-09-26",
                "temp_min": 18.0, "temp_max": 24.0, "rain_days": 0, "precipitation_mm_avg": 0.0,
            },
        ],
    }
    weather = {**_CLEAR_WEATHER, "periods": periods_with_holiday}
    text = generate_script(weather)
    assert "추석 연휴" in text


def test_batchim_particle_selection():
    # found via a real "맛집로는"/'"스시 다이"을' bug, 2026-09-01 - place names
    # come from live API data, so particle choice can't be hardcoded
    assert _has_batchim("맛집") is True  # 집 -> ㅂ batchim
    assert _has_batchim("관광지") is False  # 지 -> no batchim
    assert _has_batchim("스시 다이") is False  # 이 -> no batchim
    assert _has_batchim("서울") is True  # ㄹ batchim (irregular for 로/으로)

    assert _eul_reul("맛집") == "을"
    assert _eul_reul("스시 다이") == "를"
    assert _eun_neun("맛집") == "은"
    assert _eun_neun("스시 다이") == "는"
    assert _ro_euro("맛집") == "으로"  # regular batchim
    assert _ro_euro("관광지") == "로"  # no batchim
    assert _ro_euro("서울") == "로"  # ㄹ batchim exception


def test_recommendation_sentence_uses_correct_particles():
    recommendations = {
        "restaurant": {"displayName": {"text": "스시 다이"}, "rating": 4.6, "userRatingCount": 3241},
        "attraction": {"displayName": {"text": "센소지"}, "rating": 4.5, "userRatingCount": 128500},
    }
    text = generate_script(_CLEAR_WEATHER, recommendations)

    assert "맛집으로는" in text
    assert '"스시 다이"를 추천해요' in text
    assert "관광지로는" in text
    assert '"센소지"를 추천해요' in text


def test_rain_advisory_pools_have_ten_unique_phrases_each():
    for tier, pool in _RAIN_ADVISORY_POOLS.items():
        assert len(pool) == 10, f"{tier} has {len(pool)} phrases, expected 10"
        assert len(set(pool)) == 10, f"{tier} has duplicate phrases"


def test_rain_advisory_tier_boundaries():
    assert _rain_advisory_tier(0.0) == "light"
    assert _rain_advisory_tier(1.9) == "light"
    assert _rain_advisory_tier(2.0) == "moderate"
    assert _rain_advisory_tier(3.9) == "moderate"
    assert _rain_advisory_tier(4.0) == "heavy"
    assert _rain_advisory_tier(50.0) == "heavy"


def test_temp_advisory_pools_have_ten_unique_phrases_each():
    for tier, pool in _TEMP_ADVISORY_POOLS.items():
        assert len(pool) == 10, f"{tier} has {len(pool)} phrases, expected 10"
        assert len(set(pool)) == 10, f"{tier} has duplicate phrases"


def test_temp_advisory_tier_boundaries():
    assert _temp_advisory_tier(24.9) == "mild"
    assert _temp_advisory_tier(25.0) == "t25"
    assert _temp_advisory_tier(28.9) == "t27"
    assert _temp_advisory_tier(29.9) == "t29"
    assert _temp_advisory_tier(30.0) == "t30"
    assert _temp_advisory_tier(32.9) == "t30"
    assert _temp_advisory_tier(33.0) == "t33"
    assert _temp_advisory_tier(35.0) == "t35"


def test_travel_tip_uses_temp_pool_when_filled_and_not_rainy():
    hot_clear_weather = {
        "temperature": {"max": 31.0},
        "precipitation": {"hours_with_rain": 0, "max_probability_pct": 10},
    }
    tip = _travel_tip(hot_clear_weather)
    assert tip in _TEMP_ADVISORY_POOLS["t30"]


def test_travel_tip_falls_back_to_generic_below_all_temp_bands():
    # 20도 -> tier "mild" (below the lowest band, 25도) -> no pool -> old generic fallback
    mild_weather = {
        "temperature": {"max": 20.0},
        "precipitation": {"hours_with_rain": 0, "max_probability_pct": 5},
    }
    assert _travel_tip(mild_weather) == "가벼운 겉옷 하나면 충분해요."


def test_travel_tip_uses_each_filled_temp_band():
    for tier_temp, tier_name in [(25.0, "t25"), (27.0, "t27"), (29.0, "t29"), (30.0, "t30"), (33.0, "t33"), (35.0, "t35")]:
        weather = {
            "temperature": {"max": tier_temp},
            "precipitation": {"hours_with_rain": 0, "max_probability_pct": 5},
        }
        assert _travel_tip(weather) in _TEMP_ADVISORY_POOLS[tier_name]


def test_cold_advisory_pool_has_ten_unique_phrases():
    assert len(_COLD_ADVISORY_POOL) == 10
    assert len(set(_COLD_ADVISORY_POOL)) == 10


def test_travel_tip_uses_cold_pool_below_threshold():
    # GPT/PD review 2026-10-02 (응답대상:2026-10-02 14:30): 한파 is keyed off
    # the near-term *minimum* temp, not max - a mild-max/cold-min day (e.g.
    # clear autumn morning) should still get the cold-snap line.
    cold_weather = {
        "temperature": {"min": 2.0, "max": 15.0},
        "precipitation": {"hours_with_rain": 0, "max_probability_pct": 5},
    }
    assert _travel_tip(cold_weather) in _COLD_ADVISORY_POOL


def test_travel_tip_cold_threshold_boundary():
    at_threshold = {
        "temperature": {"min": _COLD_SNAP_THRESHOLD_C, "max": 20.0},
        "precipitation": {"hours_with_rain": 0, "max_probability_pct": 5},
    }
    just_below = {
        "temperature": {"min": _COLD_SNAP_THRESHOLD_C - 0.1, "max": 20.0},
        "precipitation": {"hours_with_rain": 0, "max_probability_pct": 5},
    }
    assert _travel_tip(at_threshold) not in _COLD_ADVISORY_POOL
    assert _travel_tip(just_below) in _COLD_ADVISORY_POOL


def test_travel_tip_rain_takes_priority_over_cold():
    rainy_and_cold = {
        "temperature": {"min": -2.0, "max": 10.0},
        "precipitation": {"hours_with_rain": 8, "max_probability_pct": 80},
    }
    assert _travel_tip(rainy_and_cold) == "우산은 필수로 챙기세요."
