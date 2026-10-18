import json
import wave
from pathlib import Path

import pytest

from weather_studio import editor, ffmpeg_util, higgsfield_shots, subtitles

_SHOTLIST = {
    "scenes": [
        {"scene_id": "scene_01", "description": "windy scene", "duration_sec": 6, "source_type": "windy"},
        {"scene_id": "scene_02", "description": "stock scene", "duration_sec": 5, "source_type": "stock"},
        {"scene_id": "scene_03", "description": "ai scene", "duration_sec": 5, "source_type": "ai"},
    ]
}


def _write_fake_wav(path, duration_sec=1.0, framerate=22050):
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(framerate)
        wf.writeframes(b"\x00\x00" * int(duration_sec * framerate))


def test_resolve_scene_source_windy_and_ai(tmp_path):
    (tmp_path / "windy").mkdir()
    (tmp_path / "windy" / "shot01.mp4").write_bytes(b"fake")
    (tmp_path / "ai").mkdir()
    (tmp_path / "ai" / "scene_03.mp4").write_bytes(b"fake")

    windy_scene = {"scene_id": "scene_01", "source_type": "windy"}
    ai_scene = {"scene_id": "scene_03", "source_type": "ai"}
    missing_ai_scene = {"scene_id": "scene_09", "source_type": "ai"}

    assert editor.resolve_scene_source(windy_scene, tmp_path, []) == tmp_path / "windy" / "shot01.mp4"
    assert editor.resolve_scene_source(ai_scene, tmp_path, []) == tmp_path / "ai" / "scene_03.mp4"
    assert editor.resolve_scene_source(missing_ai_scene, tmp_path, []) is None


def test_resolve_scene_source_picks_up_higgsfield_fulfilled_file(tmp_path):
    """higgsfield_shots.py names its manifest entries' output_path using the
    same ai/{scene_id}.mp4 convention editor.py already looks for - once a
    human/session fulfills the manifest and drops the file there, no code
    change is needed on the editor.py side (GPT/PD review 2026-10-02: this
    is now the primary fulfillment path for "ai" scenes)."""
    ai_scene = {"scene_id": "scene_03", "source_type": "ai", "description": "Tokyo clear skyline, cinematic"}

    manifest_path = higgsfield_shots.write_higgsfield_manifest([ai_scene], tmp_path / "ai")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    expected_output_path = Path(manifest["entries"][0]["output_path"])

    # simulate fulfillment: a human/session generated the clip and saved it
    # exactly where the manifest said to
    expected_output_path.write_bytes(b"fake-higgsfield-mp4-bytes")

    assert editor.resolve_scene_source(ai_scene, tmp_path, []) == expected_output_path


def test_resolve_scene_source_stock_consumes_pool_in_order(tmp_path):
    pool = [tmp_path / "a.mp4", tmp_path / "b.mp4"]
    scene = {"scene_id": "scene_02", "source_type": "stock"}

    first = editor.resolve_scene_source(scene, tmp_path, pool)
    second = editor.resolve_scene_source(scene, tmp_path, pool)
    third = editor.resolve_scene_source(scene, tmp_path, pool)

    assert first == tmp_path / "a.mp4"
    assert second == tmp_path / "b.mp4"
    assert third is None
    assert pool == []


def test_rescaled_durations_matches_narration_length():
    scenes = _SHOTLIST["scenes"]
    durations = editor._rescaled_durations(scenes, narration_duration_sec=32.0)

    assert sum(durations) == pytest.approx(32.0, abs=0.01)
    # relative proportions (6:5:5) preserved
    assert durations[0] > durations[1] == pytest.approx(durations[2])


@pytest.mark.skipif(not ffmpeg_util.is_available(), reason="ffmpeg not available in this environment")
def test_assemble_final_video_with_all_placeholders(tmp_path):
    narration_path = tmp_path / "narration.wav"
    _write_fake_wav(narration_path, duration_sec=3.0)

    captions_path = tmp_path / "captions.srt"
    subtitles.write_captions_srt("테스트 원고입니다.", 3.0, captions_path)

    output_path = tmp_path / "final" / "output.mp4"
    status = editor.assemble_final_video(_SHOTLIST, tmp_path, narration_path, captions_path, output_path)

    assert status["status"] == "assembled", status.get("error")
    assert status["placeholder_count"] == 3
    assert output_path.exists()
    assert output_path.stat().st_size > 1000

    duration = ffmpeg_util.probe_duration_sec(output_path)
    assert duration == pytest.approx(3.0, abs=0.5)


@pytest.mark.skipif(not ffmpeg_util.is_available(), reason="ffmpeg not available in this environment")
def test_assemble_final_video_uses_real_windy_source(tmp_path):
    ffmpeg = ffmpeg_util.resolve_ffmpeg()
    windy_dir = tmp_path / "windy"
    windy_dir.mkdir()
    import subprocess

    subprocess.run(
        [ffmpeg, "-y", "-f", "lavfi", "-i", "color=c=red:s=320x240:d=2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         str(windy_dir / "shot01.mp4")],
        capture_output=True, check=True,
    )

    narration_path = tmp_path / "narration.wav"
    _write_fake_wav(narration_path, duration_sec=4.0)
    captions_path = tmp_path / "captions.srt"
    subtitles.write_captions_srt("테스트.", 4.0, captions_path)

    shotlist = {"scenes": [_SHOTLIST["scenes"][0]]}  # windy scene only
    output_path = tmp_path / "final" / "output.mp4"
    status = editor.assemble_final_video(shotlist, tmp_path, narration_path, captions_path, output_path)

    assert status["status"] == "assembled", status.get("error")
    assert status["placeholder_count"] == 0
    assert status["sources_used"][0]["source"] == str((windy_dir / "shot01.mp4").resolve())
