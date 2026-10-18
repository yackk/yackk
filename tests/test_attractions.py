import json

from weather_studio import attractions


class _FakeResponse:
    def __init__(self, status_code: int, places: list[dict] | None = None, text: str = ""):
        self.status_code = status_code
        self._places = places or []
        self.text = text

    def json(self):
        return {"places": self._places}


def _place(name: str, rating: float, review_count: int) -> dict:
    return {"displayName": {"text": name}, "rating": rating, "userRatingCount": review_count}


def test_no_api_key_returns_empty(monkeypatch):
    monkeypatch.delenv("GOOGLE_PLACES_API_KEY", raising=False)

    result = attractions.find_recommendations("도쿄")

    assert result == {"restaurant": None, "attraction": None}


def test_pick_best_filters_low_review_count_and_sorts_by_rating():
    places = [
        _place("리뷰 적은 맛집", 4.9, 5),  # below min_reviews, excluded
        _place("평범한 맛집", 4.2, 500),
        _place("최고 맛집", 4.7, 1200),
    ]
    best = attractions._pick_best(places)
    assert best["displayName"]["text"] == "최고 맛집"


def test_find_recommendations_with_injected_client(monkeypatch):
    monkeypatch.setenv("GOOGLE_PLACES_API_KEY", "fake-key-for-test")

    def _fake_http_post(url, *, api_key, field_mask, text_query):
        if "맛집" in text_query:
            return _FakeResponse(200, places=[_place("스시 다이", 4.6, 3241)])
        return _FakeResponse(200, places=[_place("센소지", 4.5, 128500)])

    result = attractions.find_recommendations("도쿄", http_post=_fake_http_post)

    assert result["restaurant"]["displayName"]["text"] == "스시 다이"
    assert result["attraction"]["displayName"]["text"] == "센소지"


def test_find_recommendations_handles_api_failure_gracefully(monkeypatch):
    monkeypatch.setenv("GOOGLE_PLACES_API_KEY", "fake-key-for-test")

    def _broken_http_post(*args, **kwargs):
        raise ConnectionError("simulated: no network access to places.googleapis.com")

    result = attractions.find_recommendations("도쿄", http_post=_broken_http_post)

    assert result == {"restaurant": None, "attraction": None}


def test_write_attribution_note_written_when_recommendations_present(tmp_path):
    recommendations = {"restaurant": _place("스시 다이", 4.6, 3241), "attraction": None}
    out_path = tmp_path / "attribution.json"

    result_path = attractions.write_attribution_note(recommendations, out_path)

    assert result_path == out_path
    note = json.loads(out_path.read_text(encoding="utf-8"))
    assert note["places"]["restaurant"]["name"] == "스시 다이"
    assert "attraction" not in note["places"]


def test_write_attribution_note_skipped_when_no_recommendations(tmp_path):
    out_path = tmp_path / "attribution.json"
    result = attractions.write_attribution_note({"restaurant": None, "attraction": None}, out_path)

    assert result is None
    assert not out_path.exists()
