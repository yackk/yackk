import re
import subprocess
from pathlib import Path

import pytest

from weather_studio import ffmpeg_util
from weather_studio.windy_prototype import (
    FootageWindow,
    PLAN_KEYFRAMES,
    PLAN_MOVES,
    build_ass,
    build_filter_graph,
    default_path,
)
from weather_studio.windy_director import CameraPath


def test_default_plan_totals_thirty_seconds_with_a_move_between_every_shot():
    path = default_path()
    assert path.duration == pytest.approx(30.0)
    assert len(PLAN_MOVES) == len(PLAN_KEYFRAMES) - 1


def test_default_plan_changes_scale_every_shot_and_alternates_drift():
    zooms = [k.zoom for k in PLAN_KEYFRAMES]
    assert all(abs(b - a) >= 0.8 for a, b in zip(zooms, zooms[1:]))
    drifts = [k.drift for k in PLAN_KEYFRAMES]
    assert any(d > 0 for d in drifts) and any(d < 0 for d in drifts)
    assert all(d != 0 for d in drifts)  # never fully still


def test_default_plan_never_jumps_between_frames():
    path = default_path()
    prev = path.state_at(0)
    for i in range(1, int(path.duration * 30) + 1):
        cur = path.state_at(i / 30)
        assert abs(cur.zoom - prev.zoom) < 0.35  # <= ~0.35 zoom levels per frame, even in the dives
        prev = cur


def test_ass_has_clock_tag_and_credit_and_valid_times():
    windows = [FootageWindow(Path("a.mp4"), 0, 10.4, 5.4)]
    ass = build_ass(30, start_ts_ms=1_792_119_600_000, hours_per_sec=1.5, city_label="도쿄", windows=windows)
    assert "Dialogue: 1,0:00:00.00,0:00:00.50,Clock,,0,0,0,,도쿄 · 예보 10/16(금) 12시" in ass
    assert "참고 영상 (스톡) · 현재 날씨 아님" in ass
    assert "Windy.com" in ass
    times = re.findall(r"Dialogue: \d,(\d+:\d\d:\d\d\.\d\d),(\d+:\d\d:\d\d\.\d\d)", ass)
    assert times and all(a < b for a, b in times)
    clock_lines = [l for l in ass.splitlines() if ",Clock," in l]
    assert len(clock_lines) == 60  # 30 s at 0.5 s steps


def test_filter_graph_dissolves_footage_in_and_out_and_keeps_base_running():
    windows = [FootageWindow(Path("a.mp4"), 4.0, 10.4, 5.4), FootageWindow(Path("b.mp4"), 1.0, 22.0, 5.2)]
    graph = build_filter_graph(windows, "overlay.ass", Path("/fonts"))
    assert graph.count("fade=t=in") == 2 and graph.count("fade=t=out") == 2
    assert "[base][f1]overlay" in graph and "[o1][f2]overlay" in graph
    assert "enable='between(t,10.4,15.800)'" in graph
    assert graph.endswith("[vout]")


@pytest.mark.skipif(not ffmpeg_util.is_available(), reason="ffmpeg not available in this environment")
def test_assemble_on_synthetic_inputs_keeps_exact_duration(tmp_path):
    from weather_studio.windy_prototype import assemble

    ff = ffmpeg_util.resolve_ffmpeg()
    frames = tmp_path / "frames"
    frames.mkdir()
    subprocess.run(
        [ff, "-y", "-f", "lavfi", "-i", "color=c=0x303030:s=1920x1080:r=30:d=3", str(frames / "frame_%05d.jpg")],
        capture_output=True, check=True,
    )
    clip = tmp_path / "clip.mp4"
    subprocess.run(
        [ff, "-y", "-f", "lavfi", "-i", "testsrc=s=1280x720:r=30:d=2", "-pix_fmt", "yuv420p", str(clip)],
        capture_output=True, check=True,
    )
    out = tmp_path / "out" / "proto.mp4"
    status = assemble(frames, [FootageWindow(clip, 0.0, 1.0, 1.5, fade=0.4)], out)

    assert status["status"] == "assembled", status
    assert ffmpeg_util.probe_duration_sec(out) == pytest.approx(3.0, abs=0.15)


def test_camera_never_crosses_windys_basemap_style_swap():
    from weather_studio.windy_director import MAX_SAFE_ZOOM

    path = default_path()
    peak = max(path.state_at(i / 30).zoom for i in range(int(path.duration * 30) + 1))
    assert peak <= MAX_SAFE_ZOOM, f"zoom {peak:.2f} would flash Windy's bright street-map basemap"


def test_every_layer_switch_happens_while_footage_fully_covers_the_map():
    from weather_studio.windy_prototype import OVERLAY_SCHEDULE, default_windows

    windows = default_windows(Path("a.mp4"), Path("b.mp4"))
    assert OVERLAY_SCHEDULE[0][0] == 0.0
    for start, _name in OVERLAY_SCHEDULE[1:]:
        covered = any(w.start + w.fade <= start <= w.start + w.length - w.fade for w in windows)
        assert covered, f"layer switch at {start}s would pop: Windy swaps layers in a single frame"


def test_overlay_at_picks_the_latest_started_layer():
    from weather_studio.windy_director import overlay_at

    schedule = [(0.0, "rain"), (9.4, "temp"), (26.5, "rain")]
    assert [overlay_at(t, schedule) for t in (0, 9.39, 9.4, 20, 26.5, 30)] == ["rain", "rain", "temp", "temp", "rain", "rain"]
