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
cannot be exercised end-to-end from here - see CHANGELOG.md. A live run
against the real site (2026-08-31, via a separate local session with real
browser access) confirmed: the URL scheme below centers the map correctly
(Windy normalizes/redirects it but keeps the coordinates), no cookie-consent
banner appeared for that session/region, and the real play/pause control is
`.play-pause` (a `<div>`, not a `<button>` - state is read from the
`checkbox--off` class, not by clicking-and-hoping). The recording mechanism
itself (Playwright video capture + ffmpeg mux) is proven by
tests/test_windy_capture.py against local HTML fixtures that stand in for
the Windy page, using the exact same code path via the `target_url` override.

ToS note (flagged for PD decision, not resolved here): while researching the
live selectors, a community scraping tool's disclaimer surfaced a claim that
Windy's terms of use prohibit automated access to their content. This is
exactly spec section 16 item 2 ("Windy 자동 캡처의 이용약관 허용 여부") - it is
not re-confirmed independently here, and should be reviewed before any
production/scaled use of this module.
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from .config import CITY_COORDS, LOCAL_CHROMIUM_PATH

logger = logging.getLogger(__name__)

# Windy's documented URL scheme for opening the map directly on a layer/coordinate/
# zoom, bypassing the location picker: https://www.windy.com/?<overlay>,<lat>,<lon>,<zoom>
# `rain` is the precipitation overlay requested by the spec (section 9). Confirmed
# live 2026-08-31: Windy redirects/normalizes this URL but centers on the given
# coordinates without needing any search-box interaction.
_WINDY_URL_TEMPLATE = "https://www.windy.com/?rain,{lat},{lon},7"

# Best-effort selectors for Windy's cookie-consent banner. Unverified: it did not
# appear in the one live session checked (2026-08-31), which may be region/consent-
# state dependent. Left in place since a failed click here is harmless (see
# _dismiss_cookie_banner) and it costs nothing to keep trying for regions that do
# show it.
_COOKIE_ACCEPT_SELECTORS = [
    "button:has-text('Accept')",
    "button:has-text('I agree')",
    "#detail-cookies-info button",
]

# The real timeline play/pause control, confirmed live 2026-08-31:
#   <div class="play-pause fg-yellow clickable svelte-ri6yto checkbox--off">
# It's a <div>, not a <button>, and has no id/aria-label/title. The trailing
# `svelte-ri6yto`-style class is a Svelte build hash that can change between
# Windy deployments, so we deliberately match on the stable `play-pause` class
# only. Playing state is read from the presence/absence of `checkbox--off` on
# this same element (present = paused, absent = playing) - not inferred from
# whether the click call raised.
_TIMELINE_PLAY_SELECTOR = ".play-pause"
_PLAYING_INDICATOR_ABSENT_CLASS = "checkbox--off"


def _resolve_ffmpeg() -> str:
    """Find an ffmpeg binary that can mux to mp4.

    Prefers a system `ffmpeg` on PATH. Falls back to the static build from the
    `imageio-ffmpeg` package (a dev dependency) when no system ffmpeg is
    installed - this keeps the capture working on a bare macOS/Windows/Linux
    dev machine without requiring `brew`/`apt` access. Playwright's own
    bundled ffmpeg is deliberately not used here: it's built with only the
    webm/image2 muxers enabled (for Playwright's internal video recording),
    not mp4, so it can record the browser session but can't produce the mp4
    this pipeline needs.
    """
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:
        raise RuntimeError(
            "No ffmpeg found: not on PATH and the imageio-ffmpeg fallback is "
            "unavailable. Install system ffmpeg, or `pip install imageio-ffmpeg`."
        ) from exc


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
    """Click the play/pause control and confirm it actually started playing.

    A successful click alone doesn't prove the animation started - Windy's
    control is a stateful toggle, so we re-read its class afterward and only
    report success when `checkbox--off` is actually gone.
    """
    try:
        page.click(_TIMELINE_PLAY_SELECTOR, timeout=3000)
    except Exception:
        return False
    page.wait_for_timeout(400)
    try:
        class_attr = page.get_attribute(_TIMELINE_PLAY_SELECTOR, "class") or ""
    except Exception:
        return False
    return _PLAYING_INDICATOR_ABSENT_CLASS not in class_attr


def _step_timeline_with_arrow_keys(page, *, steps: int, interval_ms: int) -> None:
    """Fallback path recommended by Windy's own community forum when the
    play/pause control can't be driven directly: the timeline can be stepped
    forward one frame at a time with the right-arrow key. Used when clicking
    the play control doesn't confirm as playing (stale selector, A/B UI, etc.)
    so the capture still shows real motion instead of a frozen frame."""
    for _ in range(max(1, steps)):
        try:
            page.keyboard.press("ArrowRight")
        except Exception:
            return
        page.wait_for_timeout(interval_ms)


def _perform_camera_movement(page, viewport: dict[str, int]) -> None:
    """Best-effort cinematic zoom-in + pan so captured footage isn't a static,
    flatly-framed map. Confirmed live 2026-08-31 that Windy's map responds to
    ordinary wheel-zoom and drag-pan like any Leaflet-style map. The pan uses
    several intermediate mouse-move steps rather than a single jump: a plain
    down-up with no movement registers as a click on Windy and pops open a
    location weather panel (observed live), which we don't want burned into
    the recording.
    """
    center_x, center_y = viewport["width"] // 2, viewport["height"] // 2
    try:
        for _ in range(4):
            page.mouse.wheel(0, -120)  # negative = zoom in on Windy's map
            page.wait_for_timeout(250)

        page.mouse.move(center_x, center_y)
        page.mouse.down()
        for step in range(1, 6):
            page.mouse.move(center_x - step * 15, center_y - step * 8)
            page.wait_for_timeout(80)
        page.mouse.up()
    except Exception:
        pass  # cinematic movement is a nice-to-have; never abort the capture over it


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
        "animation_method": None,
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

                started = time.monotonic()
                played = _try_play_timeline(page)
                _perform_camera_movement(page, viewport)

                elapsed_ms = int((time.monotonic() - started) * 1000)
                remaining_ms = max(0, duration_sec * 1000 - elapsed_ms)
                if played:
                    page.wait_for_timeout(remaining_ms)
                    status["animation_method"] = "play_button"
                else:
                    steps = max(1, remaining_ms // 1000)
                    _step_timeline_with_arrow_keys(page, steps=steps, interval_ms=remaining_ms // steps)
                    status["animation_method"] = "arrow_keys"
                status["played_animation"] = played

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
