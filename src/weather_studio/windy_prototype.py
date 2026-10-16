"""30-second Windy motion prototype (2026-10-16): plan + overlay + assembly.

Rules applied (see ARCHITECTURE.md "Windy motion rules" for the evidence):
  1. Anchor-locked continuous travel - one unbroken Windy session whose camera
     dives into / pulls out of a fixed anchor (Tokyo). Stock footage never
     hard-cuts in: it dissolves in while the map is still diving, starts
     pushed in and keeps pushing, then dissolves out while the camera pulls
     away. The map and the forecast clock keep running underneath.
  2. Never-still rhythm - holds are short and always drifting (push/pull
     alternates shot to shot), moves are eased 1-1.6 s, scale changes by at
     least one zoom step every shot.

Colour: Windy's neutral grey basemap + its blue rain layer stay untouched; the
only added colour is one warm accent (amber) for the forecast clock, plus white
text with a dark outline - mirroring the neutral-plus-one-accent palette
measured in the reference videos.
"""

from __future__ import annotations

import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from . import ffmpeg_util
from .editor import _KOREAN_FONT_FAMILY, _korean_font_path
from .windy_director import CameraPath, Keyframe, forecast_timestamp_ms, format_forecast_label

logger = logging.getLogger(__name__)

TOKYO = (35.68, 139.76)
FPS = 30
SIZE = (1920, 1080)
ACCENT_ASS = "&H0000B0FF"  # amber #FFB000 in ASS's &HAABBGGRR order

# (lat, lon, zoom, hold_sec, drift) - alternating push (+) / pull (-)
PLAN_KEYFRAMES: list[Keyframe] = [
    Keyframe(33.0, 135.0, 3.2, 2.4, +0.05),   # wide Asia-Pacific, slow push
    Keyframe(36.0, 138.6, 5.2, 2.2, -0.05),   # Japan, settles back
    Keyframe(35.85, 139.6, 7.4, 2.2, +0.06),  # Kanto
    Keyframe(*TOKYO, 10.4, 5.4, +0.08),       # dive onto the anchor; footage 1 sits here
    Keyframe(35.45, 139.85, 8.2, 2.0, -0.05), # pull out to the bay
    Keyframe(35.40, 139.55, 9.2, 1.0, +0.05), # Yokohama side
    Keyframe(35.69, 139.70, 10.8, 4.8, +0.05),# dive to Shinjuku; footage 2 sits here (zoom stays under the basemap swap)
    Keyframe(35.9, 138.5, 4.0, 1.8, -0.04),   # big pull-out to close
]
PLAN_MOVES: list[float] = [1.0, 1.0, 1.2, 1.2, 1.0, 1.2, 1.6]

# Rain reads well on the wide shots but is empty around Tokyo this week, so the
# regional section switches to temperature (diurnal change shows at any scale).
# Windy swaps layers instantly (the whole frame changes colour in one frame,
# measured 2026-10-16: a camera move does not hide it), so every switch is
# placed while a footage clip fully covers the map (checked in tests).
OVERLAY_SCHEDULE: list[tuple[float, str]] = [(0.0, "rain"), (11.3, "temp"), (25.5, "rain")]


@dataclass(frozen=True)
class FootageWindow:
    path: Path
    src_start: float  # seconds into the source clip
    start: float      # when it begins on the output timeline
    length: float
    fade: float = 0.8
    push: float = 0.10  # total extra scale reached by the end of the window


def default_path() -> CameraPath:
    return CameraPath(PLAN_KEYFRAMES, move_sec=PLAN_MOVES)


def default_windows(shibuya: Path, city_life: Path) -> list[FootageWindow]:
    return [
        FootageWindow(Path(shibuya), src_start=4.0, start=10.4, length=5.4),
        FootageWindow(Path(city_life), src_start=1.0, start=22.0, length=5.2),
    ]


def _ass_time(t: float) -> str:
    cs = int(round(t * 100))
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, c = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def build_ass(
    duration: float,
    *,
    start_ts_ms: int,
    hours_per_sec: float,
    city_label: str,
    windows: Sequence[FootageWindow],
    step: float = 0.5,
) -> str:
    """Overlay text: amber forecast clock (bottom-left), a 'stock footage' tag
    while a clip is on screen so it can't be mistaken for current conditions,
    and the data credit (bottom-right)."""
    header = (
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1920\nPlayResY: 1080\nWrapStyle: 2\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding\n"
        f"Style: Clock,{_KOREAN_FONT_FAMILY},46,{ACCENT_ASS},&H000000FF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,3,0,1,64,64,56,1\n"
        f"Style: Tag,{_KOREAN_FONT_FAMILY},34,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,3,0,7,64,64,48,1\n"
        f"Style: Credit,{_KOREAN_FONT_FAMILY},24,&HB4FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,2,0,3,64,64,40,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    lines: list[str] = []
    t = 0.0
    while t < duration - 1e-9:
        end = min(duration, t + step)
        label = format_forecast_label(forecast_timestamp_ms(t, start_ts_ms, hours_per_sec), city_label)
        lines.append(f"Dialogue: 1,{_ass_time(t)},{_ass_time(end)},Clock,,0,0,0,,{label}")
        t = end
    for w in windows:
        lines.append(f"Dialogue: 2,{_ass_time(w.start)},{_ass_time(w.start + w.length)},Tag,,0,0,0,,참고 영상 (스톡) · 현재 날씨 아님")
    lines.append(f"Dialogue: 1,{_ass_time(0)},{_ass_time(duration)},Credit,,0,0,0,,Weather data: Windy.com · ECMWF")
    return header + "\n".join(lines) + "\n"


def build_filter_graph(windows: Sequence[FootageWindow], ass_name: str | None, fontsdir: Path | None) -> str:
    w, h = SIZE
    parts = [f"[0:v]fps={FPS},format=yuv420p[base]"]
    last = "base"
    for i, win in enumerate(windows, start=1):
        frames = int(round(win.length * FPS))
        parts.append(
            f"[{i}:v]fps={FPS},scale={w*2}:{h*2}:force_original_aspect_ratio=increase,crop={w*2}:{h*2},"
            f"zoompan=z='1+{win.push}*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={w}x{h}:fps={FPS},"
            f"format=yuva420p,fade=t=in:st=0:d={win.fade}:alpha=1,"
            f"fade=t=out:st={win.length - win.fade:.3f}:d={win.fade}:alpha=1,setpts=PTS+{win.start}/TB[f{i}]"
        )
        parts.append(
            f"[{last}][f{i}]overlay=eof_action=pass:enable='between(t,{win.start},{win.start + win.length:.3f})'[o{i}]"
        )
        last = f"o{i}"
    if ass_name and fontsdir:
        parts.append(f"[{last}]subtitles={ass_name}:fontsdir={fontsdir}[vout]")
    else:
        parts.append(f"[{last}]null[vout]")
    return ";".join(parts)


def assemble(
    frames_dir: Path,
    windows: Sequence[FootageWindow],
    out_path: Path,
    *,
    ass_text: str | None = None,
    crf: int = 18,
) -> dict[str, Any]:
    """Encode numbered frames + footage windows (+ overlay text) to mp4."""
    frames_dir, out_path = Path(frames_dir).resolve(), Path(out_path).resolve()
    status: dict[str, Any] = {"status": "failed", "output_path": None, "error": None}
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        font = _korean_font_path()
        ass_name = None
        if ass_text and font is not None:
            (out_path.parent / "overlay.ass").write_text(ass_text, encoding="utf-8")
            ass_name = "overlay.ass"
        graph = build_filter_graph(windows, ass_name, font.parent if font else None)
        cmd = [ffmpeg_util.resolve_ffmpeg(), "-y", "-framerate", str(FPS), "-i", str(frames_dir / "frame_%05d.jpg")]
        for win in windows:
            cmd += ["-ss", f"{win.src_start}", "-t", f"{win.length}", "-i", str(Path(win.path).resolve())]
        cmd += [
            "-filter_complex", graph, "-map", "[vout]", "-an",
            "-c:v", "libx264", "-crf", str(crf), "-pix_fmt", "yuv420p", "-r", str(FPS), out_path.name,
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, cwd=out_path.parent)
        if result.returncode != 0:
            raise RuntimeError(f"ffmpeg failed (exit {result.returncode}): {result.stderr[-2000:]}")
        status.update(status="assembled", output_path=str(out_path), overlay_text=bool(ass_name))
    except Exception as exc:  # noqa: BLE001 - best-effort layer, same contract as editor.py
        logger.warning("Prototype assembly failed: %s", exc)
        status["error"] = f"{type(exc).__name__}: {exc}"
    return status
