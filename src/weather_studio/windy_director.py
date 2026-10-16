"""Scripted-camera, frame-stepped Windy capture (prototype, 2026-10-16).

Why this exists next to windy_capture.py: the real-time recorder there shows
one fixed-zoom map with a tiny drag, and Windy's own `flyTo` ignores its
duration (it jumps to the target - measured 2026-10-16). Smooth, controlled
camera motion therefore has to be driven frame by frame: set the camera and
forecast timestamp for frame N, screenshot, repeat, then encode.

Two rules (derived from the reference-video analysis, see ARCHITECTURE.md):
  1. One unbroken session - the map, weather layer and forecast clock run for
     the whole video; every "scene change" is a camera move, never a restart.
  2. Hold -> move -> settle - eased 0.6-1.5 s moves separated by holds in
     which the data keeps flowing (forecast time advances) and the camera
     drifts slightly so the frame is never perfectly frozen.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Sequence

from .config import LOCAL_CHROMIUM_PATH

logger = logging.getLogger(__name__)

WINDY_URL = "https://www.windy.com/?rain,{lat},{lon},{zoom}"

# Everything in Windy's DOM except the map. Hides search box (which shows the
# viewer's auto-detected location), forecast panel, menu, timeline, logo.
_HIDE_UI_CSS = "body > *:not(#map-container) { display: none !important; }"

# Windy swaps its dark grey basemap for a bright street map somewhere between
# zoom 11.2 and 11.6 (measured 2026-10-16, mean luminance 104 -> 200). Crossing
# it mid-video is a visible flash, so camera paths must stay below this.
MAX_SAFE_ZOOM = 11.2


@dataclass(frozen=True)
class CameraState:
    lat: float
    lon: float
    zoom: float


@dataclass(frozen=True)
class Keyframe:
    lat: float
    lon: float
    zoom: float
    hold_sec: float
    # Zoom units per second during the hold (+ push in, - pull out). None uses
    # the path default. Alternating the sign shot to shot keeps each shot
    # feeling different even when nothing else changes.
    drift: float | None = None


@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    kind: str  # "hold" or "move"
    a: CameraState
    b: CameraState


def smootherstep(u: float) -> float:
    u = min(1.0, max(0.0, u))
    return u * u * u * (u * (u * 6 - 15) + 10)


def fly(a: CameraState, b: CameraState, u: float) -> CameraState:
    """Eased move from a to b, u in [0, 1].

    Zoom follows the eased curve. The pan fraction is derived from the zoom so
    the on-screen speed stays even: a map at low zoom shows huge distances in
    few pixels, so most of the geographic pan happens early in a zoom-in and
    late in a zoom-out (same idea as Leaflet's flyTo, which Windy disables).
    """
    e = smootherstep(u)
    zoom = a.zoom + (b.zoom - a.zoom) * e
    if abs(b.zoom - a.zoom) < 1e-9:
        s = e
    else:
        inv0, inv1, invz = 2.0**-a.zoom, 2.0**-b.zoom, 2.0**-zoom
        s = (invz - inv0) / (inv1 - inv0)
    return CameraState(a.lat + (b.lat - a.lat) * s, a.lon + (b.lon - a.lon) * s, zoom)


class CameraPath:
    """Holds (with slow zoom drift) and eased moves between keyframes."""

    def __init__(self, keyframes: Sequence[Keyframe], move_sec: float | Sequence[float] = 1.2, drift_zoom_per_sec: float = 0.03):
        if len(keyframes) < 2:
            raise ValueError("a camera path needs at least two keyframes")
        n_moves = len(keyframes) - 1
        moves = [float(move_sec)] * n_moves if isinstance(move_sec, (int, float)) else [float(m) for m in move_sec]
        if len(moves) != n_moves or any(m <= 0 for m in moves):
            raise ValueError("move_sec must be positive, one per gap between keyframes")
        self.segments: list[Segment] = []
        t = 0.0
        for i, kf in enumerate(keyframes):
            drift = drift_zoom_per_sec if kf.drift is None else kf.drift
            base = CameraState(kf.lat, kf.lon, kf.zoom)
            drifted = CameraState(kf.lat, kf.lon, kf.zoom + drift * kf.hold_sec)
            self.segments.append(Segment(t, t + kf.hold_sec, "hold", base, drifted))
            t += kf.hold_sec
            if i < n_moves:
                nxt = keyframes[i + 1]
                self.segments.append(Segment(t, t + moves[i], "move", drifted, CameraState(nxt.lat, nxt.lon, nxt.zoom)))
                t += moves[i]
        self.duration = t

    def state_at(self, t: float) -> CameraState:
        t = min(max(t, 0.0), self.duration)
        for seg in self.segments:
            if t <= seg.end or seg is self.segments[-1]:
                span = seg.end - seg.start
                u = 0.0 if span <= 0 else (t - seg.start) / span
                if seg.kind == "hold":
                    return CameraState(
                        seg.a.lat + (seg.b.lat - seg.a.lat) * u,
                        seg.a.lon + (seg.b.lon - seg.a.lon) * u,
                        seg.a.zoom + (seg.b.zoom - seg.a.zoom) * u,
                    )
                return fly(seg.a, seg.b, u)
        raise AssertionError("unreachable")  # pragma: no cover


def overlay_at(t: float, schedule: Sequence[tuple[float, str]]) -> str:
    """Active Windy layer at time t from a (start_sec, overlay) schedule."""
    active = schedule[0][1]
    for start, name in schedule:
        if t >= start:
            active = name
    return active


def forecast_timestamp_ms(t: float, start_ts_ms: int, hours_per_sec: float) -> int:
    """Forecast clock: advances linearly for the whole video, never resets."""
    return int(start_ts_ms + t * hours_per_sec * 3600 * 1000)


def format_forecast_label(ts_ms: int, city_label: str, utc_offset_hours: int = 9) -> str:
    from datetime import datetime, timedelta, timezone

    local = datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc) + timedelta(hours=utc_offset_hours)
    weekday = "월화수목금토일"[local.weekday()]
    return f"{city_label} · 예보 {local.month}/{local.day}({weekday}) {local.hour:02d}시"


def _resolve_chromium() -> str | None:
    return LOCAL_CHROMIUM_PATH if Path(LOCAL_CHROMIUM_PATH).exists() else None


def capture_continuous_session(
    path: CameraPath,
    frames_dir: Path,
    *,
    start_lat: float,
    start_lon: float,
    start_zoom: float,
    fps: int = 30,
    size: tuple[int, int] = (1920, 1080),
    hours_per_sec: float = 1.5,
    settle_ms: int = 140,
    overlay_schedule: Sequence[tuple[float, str]] = (),
    overlay_settle_ms: int = 800,
    start_offset_hours: float = 0.0,
    prewarm: bool = True,
    on_progress: Callable[[int, int], None] | None = None,
) -> dict[str, Any]:
    """Render the whole camera path as numbered JPEG frames. Never raises for
    capture-layer failures; returns a status dict (same contract as the other
    capture modules)."""
    from playwright.sync_api import sync_playwright  # lazy: heavy, browser-dependent

    frames_dir = Path(frames_dir)
    frames_dir.mkdir(parents=True, exist_ok=True)
    total = int(round(path.duration * fps)) + 1
    status: dict[str, Any] = {
        "status": "failed",
        "frames": 0,
        "expected_frames": total,
        "fps": fps,
        "size": list(size),
        "duration_sec": round(path.duration, 3),
        "hours_per_sec": hours_per_sec,
        "seconds_elapsed": None,
        "error": None,
    }
    started = time.monotonic()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=_resolve_chromium(), headless=True)
            page = browser.new_context(viewport={"width": size[0], "height": size[1]}).new_page()
            page.goto(WINDY_URL.format(lat=start_lat, lon=start_lon, zoom=start_zoom), wait_until="load", timeout=45000)
            page.wait_for_timeout(6000)
            page.add_style_tag(content=_HIDE_UI_CSS)
            page.evaluate("() => { try { W.store.set('particlesAnim', 'off'); } catch (e) {} }")
            start_ts = int(page.evaluate("() => W.store.get('timestamp')")) + int(start_offset_hours * 3600 * 1000)
            status["start_timestamp_ms"] = start_ts
            status["start_offset_hours"] = start_offset_hours

            current_overlay = {"name": None}

            def apply(t: float) -> bool:
                """Set camera, forecast time and layer for time t; True if the layer changed."""
                cam = path.state_at(t)
                ts = forecast_timestamp_ms(t, start_ts, hours_per_sec)
                page.evaluate(
                    "([lat, lon, z, ts]) => { W.map.map.setView([lat, lon], z, {animate: false}); W.store.set('timestamp', ts); }",
                    [cam.lat, cam.lon, cam.zoom, ts],
                )
                wanted = overlay_at(t, overlay_schedule) if overlay_schedule else None
                if wanted and wanted != current_overlay["name"]:
                    page.evaluate("(o) => W.store.set('overlay', o)", wanted)
                    current_overlay["name"] = wanted
                    return True
                return False

            def settle() -> None:
                page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
                page.wait_for_timeout(settle_ms)

            if prewarm:  # one fast pass so every tile / forecast hour is cached before the real pass
                for i in range(0, total, max(1, fps // 3)):
                    changed = apply(i / fps)
                    page.wait_for_timeout(250 + (overlay_settle_ms if changed else 0))
                current_overlay["name"] = None  # the real pass re-applies the first layer

            for i in range(total):
                changed = apply(i / fps)
                if changed:
                    page.wait_for_timeout(overlay_settle_ms)
                settle()
                page.screenshot(path=str(frames_dir / f"frame_{i:05d}.jpg"), type="jpeg", quality=90)
                status["frames"] = i + 1
                if on_progress:
                    on_progress(i + 1, total)
            browser.close()
        status["status"] = "captured"
    except Exception as exc:  # noqa: BLE001 - best-effort capture layer
        logger.warning("Continuous Windy capture failed: %s", exc)
        status["error"] = f"{type(exc).__name__}: {exc}"
    status["seconds_elapsed"] = round(time.monotonic() - started, 1)
    return status


def write_status(status: dict[str, Any], out_path: Path) -> Path:
    out_path = Path(out_path)
    out_path.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_path
