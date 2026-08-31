from weather_studio.script import generate_script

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


def test_script_includes_required_elements():
    text = generate_script(_RAINY_WEATHER)
    assert "도쿄" in text  # city name (Korean label)
    assert "주말" in text  # timeframe
    assert "우산" in text  # travel tip triggered by rain


def test_script_length_within_target_range():
    for weather in (_RAINY_WEATHER, _CLEAR_WEATHER):
        text = generate_script(weather)
        assert 100 <= len(text) <= 170, f"length {len(text)} out of range: {text!r}"


def test_script_tip_varies_by_condition():
    rainy_text = generate_script(_RAINY_WEATHER)
    clear_text = generate_script(_CLEAR_WEATHER)
    assert rainy_text != clear_text
