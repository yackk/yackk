"""Validates the actual Playwright-record + ffmpeg-mux mechanism end to end.

Points capture_windy_video() at local HTML fixtures instead of www.windy.com,
because this sandbox's egress policy blocks non-package-registry hosts (see
CHANGELOG.md). fixtures/windy_mock.html mirrors the real Windy timeline
control confirmed live on 2026-08-31 (a `.play-pause` div toggling a
`checkbox--off` class, not a button) plus its cookie-consent banner.
fixtures/windy_mock_no_controls.html deliberately omits the play control, to
exercise the arrow-key fallback path. Everything downstream of navigation -
video recording, play-button/arrow-key driving, ffmpeg mux to mp4 - is
exercised for real, unmocked.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

from weather_studio.windy_capture import capture_windy_video

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "windy_mock.html"
NO_CONTROLS_FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "windy_mock_no_controls.html"


def _ffprobe_duration_sec(video_path: Path) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video_path)],
        capture_output=True, text=True, check=True,
    )
    return float(result.stdout.strip())


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not available in this environment")
def test_capture_against_local_fixture_produces_valid_mp4(tmp_path):
    output_path = tmp_path / "shot01.mp4"

    status = capture_windy_video(
        "Tokyo",
        output_path,
        target_url=f"file://{FIXTURE_PATH}",
        duration_sec=3,
    )

    assert status["status"] == "captured", status.get("error")
    assert status["played_animation"] is True, "the fixture's .play-pause control should have toggled to playing"
    assert status["animation_method"] == "play_button"
    assert output_path.exists()
    assert output_path.stat().st_size > 1000  # not an empty/corrupt file

    duration = _ffprobe_duration_sec(output_path)
    assert duration >= 2.0, f"expected roughly 3s of recording, got {duration}s"


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not available in this environment")
def test_capture_falls_back_to_arrow_keys_when_no_play_control_exists(tmp_path):
    output_path = tmp_path / "shot01.mp4"

    status = capture_windy_video(
        "Tokyo",
        output_path,
        target_url=f"file://{NO_CONTROLS_FIXTURE_PATH}",
        duration_sec=3,
    )

    assert status["status"] == "captured", status.get("error")
    assert status["played_animation"] is False
    assert status["animation_method"] == "arrow_keys"
    assert output_path.exists()
    assert output_path.stat().st_size > 1000


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not available in this environment")
def test_capture_failure_is_reported_not_raised(tmp_path):
    output_path = tmp_path / "shot01.mp4"

    status = capture_windy_video(
        "Tokyo",
        output_path,
        target_url="file:///nonexistent/path/does-not-exist.html",
        duration_sec=1,
    )

    assert status["status"] == "failed"
    assert status["error"]
    assert not output_path.exists()
