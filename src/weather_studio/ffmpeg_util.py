"""Shared ffmpeg binary resolution, used by windy_capture.py and editor.py.

Prefers the static build from the `imageio-ffmpeg` package (a dev
dependency) over any system `ffmpeg` on PATH - inverted from the original
version of this module on 2026-10-02 after a real regression: the user
installed Homebrew's `ffmpeg` (9.0.1) between sessions, its default formula
is built *without* `--enable-libass`, and this module's old "prefer system
PATH" order silently started feeding editor.py's subtitle-burn-in step a
binary with no `subtitles` filter at all ("No such filter: 'subtitles'"),
breaking tests that had been green all along. imageio-ffmpeg's build is a
pinned, verified-feature-complete dependency (libx264/libass/freetype/
fontconfig/libmp3lame - see ARCHITECTURE.md); system ffmpeg varies
unpredictably by how the user happened to install it, so it's now only a
fallback for when imageio-ffmpeg itself isn't installed. Playwright's own
bundled ffmpeg is deliberately never used here either: it's built with only
the webm/image2 muxers enabled (for Playwright's internal video recording),
not mp4, so it can record a browser session but can't mux or filter to the
mp4 this pipeline needs.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path


def resolve_ffmpeg() -> str:
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        found = shutil.which("ffmpeg")
        if found:
            return found
        raise RuntimeError(
            "No ffmpeg found: imageio-ffmpeg isn't installed and no system "
            "ffmpeg is on PATH. `pip install imageio-ffmpeg`, or install "
            "system ffmpeg with libass/libx264 support."
        ) from None


def is_available() -> bool:
    try:
        resolve_ffmpeg()
        return True
    except RuntimeError:
        return False


_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")


def probe_duration_sec(path) -> float:
    """Read a media file's duration using ffmpeg itself (no ffprobe needed -
    ffprobe isn't bundled by imageio-ffmpeg, and requiring a second binary
    just for duration would reintroduce the same portability trap as the
    original hardcoded ffmpeg path)."""
    path = Path(path)
    if not path.exists():
        # Checked up front rather than left to ffmpeg's own error: ffmpeg's
        # stderr for a missing file is dominated by its library-version
        # banner, which previously made the raised error noisy and buried
        # the one line ("No such file or directory") that actually matters.
        raise RuntimeError(f"Could not determine duration of {path}: file does not exist")

    ffmpeg = resolve_ffmpeg()
    result = subprocess.run(
        [ffmpeg, "-i", str(path)],
        capture_output=True,
        text=True,
    )
    match = _DURATION_RE.search(result.stderr)
    if not match:
        raise RuntimeError(f"Could not determine duration of {path}: {result.stderr[-500:]}")
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
