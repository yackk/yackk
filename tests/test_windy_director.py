import math

import pytest

from weather_studio.windy_director import (
    CameraPath,
    CameraState,
    Keyframe,
    fly,
    forecast_timestamp_ms,
    format_forecast_label,
    smootherstep,
)

WIDE = Keyframe(36.0, 138.0, 3.3, hold_sec=2.0)
JAPAN = Keyframe(36.5, 138.5, 5.4, hold_sec=2.0)
TOKYO = Keyframe(35.68, 139.76, 9.5, hold_sec=3.0)


def test_smootherstep_endpoints_and_monotonic():
    assert smootherstep(0) == 0 and smootherstep(1) == 1
    values = [smootherstep(i / 50) for i in range(51)]
    assert values == sorted(values)
    assert smootherstep(-3) == 0 and smootherstep(4) == 1


def test_fly_hits_both_endpoints_exactly():
    a, b = CameraState(36.0, 138.0, 3.3), CameraState(35.68, 139.76, 9.5)
    start, end = fly(a, b, 0), fly(a, b, 1)
    assert (start.lat, start.lon, start.zoom) == pytest.approx((a.lat, a.lon, a.zoom))
    assert (end.lat, end.lon, end.zoom) == pytest.approx((b.lat, b.lon, b.zoom))


def test_fly_zoom_in_pans_early_so_screen_speed_stays_even():
    # at the halfway zoom of a 3.3 -> 9.5 dive most of the geographic pan is already done
    a, b = CameraState(36.0, 138.0, 3.3), CameraState(35.68, 139.76, 9.5)
    mid = next(fly(a, b, u / 200) for u in range(201) if fly(a, b, u / 200).zoom >= (a.zoom + b.zoom) / 2)
    assert (mid.lon - a.lon) / (b.lon - a.lon) > 0.8


def test_fly_without_zoom_change_is_plain_eased_pan():
    a, b = CameraState(35.0, 135.0, 6.0), CameraState(36.0, 139.0, 6.0)
    assert fly(a, b, 0.5).lon == pytest.approx(137.0)  # smootherstep(0.5) == 0.5


def test_fly_has_no_jumps_between_consecutive_frames():
    a, b = CameraState(36.0, 138.0, 3.3), CameraState(35.68, 139.76, 9.5)
    prev = fly(a, b, 0)
    for i in range(1, 31):  # a 1 s move at 30 fps
        cur = fly(a, b, i / 30)
        assert abs(cur.zoom - prev.zoom) < 0.5
        prev = cur


def test_path_duration_and_continuity_across_segment_boundaries():
    path = CameraPath([WIDE, JAPAN, TOKYO], move_sec=1.2)
    assert path.duration == pytest.approx(2.0 + 1.2 + 2.0 + 1.2 + 3.0)
    for seg_a, seg_b in zip(path.segments, path.segments[1:]):
        end_a = path.state_at(seg_a.end)
        start_b = path.state_at(seg_b.start)
        assert (end_a.lat, end_a.lon, end_a.zoom) == pytest.approx((start_b.lat, start_b.lon, start_b.zoom))


def test_hold_drifts_slightly_so_frame_is_never_frozen():
    path = CameraPath([WIDE, JAPAN], move_sec=1.0, drift_zoom_per_sec=0.03)
    assert path.state_at(1.5).zoom > path.state_at(0.5).zoom


def test_per_keyframe_drift_can_pull_out_while_others_push_in():
    push = Keyframe(36.0, 138.0, 5.0, hold_sec=2.0, drift=0.1)
    pull = Keyframe(36.0, 138.0, 5.0, hold_sec=2.0, drift=-0.1)
    path = CameraPath([push, pull], move_sec=1.0)
    assert path.state_at(1.9).zoom > 5.0
    hold2_start = path.segments[2].start
    assert path.state_at(hold2_start + 1.9).zoom < 5.0 + 0.1  # eased in from the push, then pulling out
    assert path.state_at(path.duration).zoom == pytest.approx(5.0 - 0.2)


def test_state_at_clamps_outside_the_path():
    path = CameraPath([WIDE, JAPAN], move_sec=1.0)
    first, last = path.state_at(-5), path.state_at(999)
    assert first.zoom == pytest.approx(WIDE.zoom)
    assert last.zoom >= JAPAN.zoom


def test_path_rejects_bad_input():
    with pytest.raises(ValueError):
        CameraPath([WIDE])
    with pytest.raises(ValueError):
        CameraPath([WIDE, JAPAN], move_sec=0)
    with pytest.raises(ValueError):
        CameraPath([WIDE, JAPAN, TOKYO], move_sec=[1.0])


def test_forecast_clock_is_linear_and_never_resets():
    start = 1_792_119_600_000
    t0, t1, t2 = (forecast_timestamp_ms(t, start, 1.5) for t in (0, 10, 20))
    assert t0 == start
    assert t1 - t0 == t2 - t1 == 15 * 3600 * 1000


def test_forecast_label_uses_local_time_and_korean_weekday():
    # 2026-10-16 03:00 UTC is 12:00 in Tokyo (UTC+9), a Friday
    label = format_forecast_label(1_792_119_600_000, "도쿄")
    assert label == "도쿄 · 예보 10/16(금) 12시"
    assert math.isfinite(len(label))
