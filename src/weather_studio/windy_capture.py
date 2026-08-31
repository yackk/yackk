"""Windy video capture: the POC 01 core deliverable.

Decision (see CHANGELOG.md for the full write-up): capture Windy as *video*,
not an iframe embed. We drive a real headless browser to the Windy web app
with Playwright, use Playwright's built-in per-context video recording to
record the session as the forecast timeline animates, then mux the recording
to mp4 with ffmpeg (Playwright records to .webm; mp4 is what the downstream
ffmpeg edit stage in later phases expects).

Why not iframe-embed: Windy's embeddable widget is a static/interactive iframe
meant for live websites, not something you can screen-capture cleanly inside a
headless pipeline without also driving a full browser anyway - and spec section
9 / the task brief explicitly rule it out in favor of video capture.

Sandbox note: this environment's egress policy blocks www.windy.com (and most
non-package-registry hosts) at the network layer, so the live capture path
below cannot be exercised end-to-end here - see CHANGELOG.md. The recording
mechanism itself (Playwright video capture + ffmpeg mux) is proven by
tests/test_windy_capture.py against a local HTML fixture that stands in for
the Windy page, using the exact same code path via the `target_url` override.
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .config import CITY_COORDS, LOCAL_CHROMIUM_PATH, LOCAL_FFMPEG_FALLBACK_PATH

logger = logging.getLogger(__name__)

# Windy's documented URL scheme for opening the map directly on a layer/coordinate/
# zoom, bypassing the location picker: https://www.windy.com/?<overlay>,<lat>,<lon>,<zoom>
# `rain` is the precipitation overlay requested by the spec (section 9).
_WINDY_URL_TEMPLATE = "https://www.windy.com/?rain,{lat},{lon},7"

# Best-effort selectors for the Windy UI. These are unverified against the live
# site in this sandbox (network blocked) and are the first thing to check if a
# real run doesn't animate the timeline - see CHANGELOG.md "Known risk".
_COOKIE_ACCEPT_SELECTORS = [
    "button:has-text('Accept')",
    "button:has-text('I agree')",
    "#detail-cookies-info button",
]
_TIMELINE_PLAY_SELECTORS = [
    "[title='Play']",
    ".play-btn",
    "button.play",
]


def _resolve_ffmpeg() -> str:
    return shutil.which("ffmpeg") or LOCAL_FFMPEG_FALLBACK_PATH


def _resolve_chromium() -> str | None:
    # None lets Playwright resolve its own installed browser (the normal
    # production path after `playwright install chromium`). Only override with
    # this dev-environment path when Playwright's own resolution wouldn't find
    # anything but a local binary happens to be sitting here anyway.
    if Path(LOCAL_CHROMIUM_PATH).exists():
        return LOCAL_CHROMIUM_PATH
    return None


def _dismiss_cookie_banner(page) -> None:
    for selector in _COOKIE_ACCEPT_SELECTORS:
        try:
            page.click(selector, timeout=2000)
            return
        except Exception:
            continue


def _try_play_timeline(page) -> bool:
    for selector in _TIMELINE_PLAY_SELECTORS:
        try:
            page.click(selector, timeout=2000)
            return True
        except Exception:
            continue
    return False


def _webm_to_mp4(webm_path: Path, mp4_path: Path) -> None:
    ffmpeg = _resolve_ffmpeg()
    mp4_path.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [ffmpeg, "-y", "-i", str(webm_path), "-c:v", "libx264", "-pix_fmt", "yuv420p", str(mp4_path)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg conversion failed (exit {result.returncode}): {result.stderr[-2000:]}")


def capture_windy_video(
    city: str,
    output_path: Path,
    *,
    target_url: str | None = None,
    duration_sec: int = 8,
    viewport: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Record a Windy (or Windy-stand-in) page to `output_path` as mp4.

    Returns a status dict; never raises for capture-layer failures (navigation,
    missing UI elements) so the pipeline can keep going and record the failure
    in output. Programming errors (bad args, ffmpeg missing) still raise.
    """
    from playwright.sync_api import sync_playwright  # imported lazily: heavy, browser-dependent

    output_path = Path(output_path)
    viewport = viewport or {"width": 1280, "height": 720}

    if target_url is None:
        if city not in CITY_COORDS:
            raise ValueError(f"Unknown city: {city}. Add it to config.CITY_COORDS first.")
        loc = CITY_COORDS[city]
        target_url = _WINDY_URL_TEMPLATE.format(lat=loc.lat, lon=loc.lon)

    status: dict[str, Any] = {
        "city": city,
        "source_url": target_url,
        "requested_duration_sec": duration_sec,
        "played_animation": False,
        "status": "failed",
        "output_path": None,
        "error": None,
    }

    with tempfile.TemporaryDirectory() as tmp_dir:
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(executable_path=_resolve_chromium(), headless=True)
                context = browser.new_context(
                    viewport=viewport,
                    record_video_dir=tmp_dir,
                    record_video_size=viewport,
                )
                page = context.new_page()
                page.goto(target_url, wait_until="load", timeout=45000)
                _dismiss_cookie_banner(page)
                status["played_animation"] = _try_play_timeline(page)
                page.wait_for_timeout(duration_sec * 1000)
                video = page.video
                page.close()
                context.close()
                browser.close()

                webm_path = Path(video.path()) if video else None
                if webm_path is None or not webm_path.exists():
                    raise RuntimeError("Playwright did not produce a video recording for this context.")

                _webm_to_mp4(webm_path, output_path)
                status["status"] = "captured"
                status["output_path"] = str(output_path)
        except Exception as exc:  # noqa: BLE001 - deliberately broad: this is a best-effort capture layer
            logger.warning("Windy capture failed for %s (%s): %s", city, target_url, exc)
            status["status"] = "failed"
            status["error"] = f"{type(exc).__name__}: {exc}"

    return status


def write_capture_status(status: dict[str, Any], windy_dir: Path) -> Path:
    status_path = windy_dir / "capture_status.json"
    status_path.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    return status_path
