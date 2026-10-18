import subprocess

import pytest

from weather_studio import ffmpeg_util


def test_is_available_matches_resolve_ffmpeg():
    # in this dev environment imageio-ffmpeg is always installed (it's a
    # pinned dev dependency), so both should agree it's available
    assert ffmpeg_util.is_available() is True
    assert ffmpeg_util.resolve_ffmpeg()  # doesn't raise


def test_probe_duration_sec_missing_file_raises_clear_error(tmp_path):
    missing = tmp_path / "does_not_exist.wav"

    with pytest.raises(RuntimeError, match="does not exist"):
        ffmpeg_util.probe_duration_sec(missing)


@pytest.mark.skipif(not ffmpeg_util.is_available(), reason="ffmpeg not available in this environment")
def test_probe_duration_sec_reads_real_file(tmp_path):
    ffmpeg = ffmpeg_util.resolve_ffmpeg()
    clip = tmp_path / "clip.mp4"
    subprocess.run(
        [ffmpeg, "-y", "-f", "lavfi", "-i", "color=c=red:s=64x64:d=2.5", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clip)],
        capture_output=True, check=True,
    )

    duration = ffmpeg_util.probe_duration_sec(clip)

    assert duration == pytest.approx(2.5, abs=0.2)
