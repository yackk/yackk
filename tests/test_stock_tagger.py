import pytest

from weather_studio.stock_tagger import (
    analyze_with_gemini,
    get_matching_assets,
    scan_stock_folder,
    update_asset_metadata,
)


def _make_dummy_video(path):
    path.write_bytes(b"fake mp4 bytes, content doesn't matter for the registration skeleton")


def test_scan_registers_new_video_files(tmp_path):
    stock_dir = tmp_path / "stock"
    stock_dir.mkdir()
    db_path = tmp_path / "assets.db"

    _make_dummy_video(stock_dir / "shibuya_rain.mp4")
    _make_dummy_video(stock_dir / "notes.txt")  # non-video, should be ignored

    registered = scan_stock_folder(stock_dir, db_path)

    assert len(registered) == 1
    assert registered[0]["filename"] == "shibuya_rain.mp4"


def test_scan_is_idempotent(tmp_path):
    stock_dir = tmp_path / "stock"
    stock_dir.mkdir()
    db_path = tmp_path / "assets.db"
    _make_dummy_video(stock_dir / "shibuya_rain.mp4")

    first = scan_stock_folder(stock_dir, db_path)
    second = scan_stock_folder(stock_dir, db_path)

    assert len(first) == 1
    assert len(second) == 0  # already registered, not duplicated


def test_analyze_with_gemini_is_an_explicit_stub(tmp_path):
    with pytest.raises(NotImplementedError):
        analyze_with_gemini(1, tmp_path / "assets.db")


def test_update_and_query_matching_assets(tmp_path):
    stock_dir = tmp_path / "stock"
    stock_dir.mkdir()
    db_path = tmp_path / "assets.db"
    _make_dummy_video(stock_dir / "shibuya_rain.mp4")
    scan_stock_folder(stock_dir, db_path)

    from weather_studio.stock_tagger import get_connection
    conn = get_connection(db_path)
    asset_id = conn.execute("SELECT id FROM stock_assets").fetchone()[0]
    conn.close()

    # unanalyzed rows never surface in matching queries
    assert get_matching_assets(db_path, weather="rain") == []

    update_asset_metadata(
        asset_id, db_path,
        location="Tokyo, Shibuya", weather="rain", time_of_day="night",
        shot_type="street", mood="dramatic", has_people=True, travel_score=92,
    )

    matches = get_matching_assets(db_path, weather="rain", min_travel_score=90)
    assert len(matches) == 1
    assert matches[0]["travel_score"] == 92
    assert matches[0]["has_people"] == 1
