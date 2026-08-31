"""Validates the actual Playwright-record + ffmpeg-mux mechanism end to end.

Points capture_windy_video() at a local HTML fixture (fixtures/windy_mock.html)
instead of www.windy.com, because this sandbox's egress policy blocks
non-package-registry hosts (see CHANGELOG.md). The fixture has the same shape
the real capture code expects to interact with: a cookie-consent banner and a
"Play" (title="Play") button that kicks off a canvas animation. Everything
downstream of navigation - video recording, play-button click, ffmpeg mux to
mp4 - is exercised for real, unmocked.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

from weather_studio.windy_capture import capture_windy_video

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "windy_mock.html"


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
    assert status["played_animation"] is True, "the fixture's Play button should have been clicked"
    assert output_path.exists()
    assert output_path.stat().st_size > 1000  # not an empty/corrupt file

    duration = _ffprobe_duration_sec(output_path)
    assert duration >= 2.0, f"expected roughly 3s of recording, got {duration}s"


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
