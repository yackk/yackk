"""30-second Windy motion prototype (2026-10-16): plan + overlay + assembly.

Rules applied (see ARCHITECTURE.md "Windy motion rules" for the evidence):
  1. Anchor-locked continuous travel - one unbroken Windy session whose camera
     dives into / pulls out of an anchor that matches the footage subject
     (Shibuya crossing, Akihabara). Stock footage never hard-cuts in: it
     dissolves in while the map is still diving, starts pushed in and keeps
     pushing, then dissolves out while the camera pulls away. The map and the
     forecast clock keep running underneath.
  2. Never-still rhythm - holds are short and always drifting (push/pull
     alternates shot to shot), moves are eased 1-1.6 s, scale changes by at
     least one zoom step every shot.

Information first (PM review 2026-10-16): a location chip names every shot so
the viewer always knows where the camera is, the forecast clock sits on a dark
box so it stays legible on any layer, and the story is the rain actually
arriving over Kanto in the forecast window.

Colour: Windy's neutral grey basemap + its blue rain layer stay untouched; the
only added colour is one warm accent (amber) for the clock and for keywords in
the subtitles, plus white text with a dark outline - the neutral-plus-one-accent
palette measured in the reference videos.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

from . import ffmpeg_util
from .editor import _KOREAN_FONT_FAMILY, _korean_font_path
from .windy_director import CameraPath, Keyframe, forecast_timestamp_ms, format_forecast_label

logger = logging.getLogger(__name__)

SHIBUYA = (35.659, 139.700)
AKIHABARA = (35.702, 139.774)
FPS = 30
SIZE = (1920, 1080)
ACCENT_ASS = "&H0000B0FF"  # amber #FFB000 in ASS's &HAABBGGRR order

# Forecast window: a rain event reaches Kanto about +72 h after the 2026-10-16
# 12:00 scan (measured: rain share of the Kanto frame 0.01 at +66 h, 0.45 at
# +78 h, still ~0.5 at +132 h), so starting at +66 h shows it arrive.
START_OFFSET_HOURS = 66.0
HOURS_PER_SEC = 1.5

# (lat, lon, zoom, hold_sec, drift) - alternating push (+) / pull (-)
PLAN_KEYFRAMES: list[Keyframe] = [
    Keyframe(33.0, 135.0, 3.2, 2.4, +0.05),   # wide Asia-Pacific, slow push
    Keyframe(36.0, 138.6, 5.2, 2.2, -0.05),   # Japan, settles back
    Keyframe(35.85, 139.6, 7.4, 2.2, +0.06),  # Kanto
    Keyframe(*SHIBUYA, 10.4, 5.4, +0.08),     # dive onto the anchor; footage 1 sits here
    Keyframe(35.45, 139.85, 8.2, 2.0, -0.05), # pull out to the bay
    Keyframe(35.40, 139.55, 9.2, 1.0, +0.05), # Yokohama side
    Keyframe(*AKIHABARA, 10.8, 4.8, +0.05),   # dive to Akihabara; footage 2 sits here (zoom stays under the basemap swap)
    Keyframe(35.9, 138.5, 4.0, 1.8, -0.04),   # big pull-out to close
]
PLAN_MOVES: list[float] = [1.0, 1.0, 1.2, 1.2, 1.0, 1.2, 1.6]

# Rain is the only layer: it interpolates smoothly between forecast steps. The
# temperature layer steps every 3 h (a colour pop every ~2 s here) and is
# saturated full-frame, so it is left out of the main sequence (PM 2026-10-16).
OVERLAY_SCHEDULE: list[tuple[float, str]] = [(0.0, "rain")]

# (start, end, text): which place the camera is showing, shown top-left under the clock
REGION_CHIPS: list[tuple[float, float, str]] = [
    (0.0, 3.4, "아시아·태평양"),
    (3.4, 6.6, "일본"),
    (6.6, 10.4, "간토 지방"),
    (10.4, 15.8, "도쿄 · 시부야"),
    (15.8, 18.6, "도쿄만"),
    (18.6, 21.8, "가나가와 방면"),
    (21.8, 27.2, "도쿄 · 아키하바라"),
    (27.2, 30.0, "일본 전체"),
]


@dataclass(frozen=True)
class FootageWindow:
    path: Path
    src_start: float  # seconds into the source clip
    start: float      # when it begins on the output timeline
    length: float
    fade: float = 0.8
    push: float = 0.10  # total extra scale reached by the end of the window


@dataclass(frozen=True)
class NarrationLine:
    start: float
    text: str
    highlights: tuple[str, ...] = field(default_factory=tuple)  # words drawn in the accent colour


def default_path() -> CameraPath:
    return CameraPath(PLAN_KEYFRAMES, move_sec=PLAN_MOVES)


def default_windows(shibuya: Path, city_life: Path) -> list[FootageWindow]:
    return [
        FootageWindow(Path(shibuya), src_start=4.0, start=10.4, length=5.4),
        FootageWindow(Path(city_life), src_start=1.0, start=22.0, length=5.2),
    ]


def place_narration(lines: Sequence[NarrationLine], durations: Sequence[float], *, total: float, gap: float = 0.2) -> list[tuple[float, float]]:
    """(start, end) per line from measured speech lengths. Raises if a line would
    run into the next one or past the end of the video, so the script is fixed
    instead of silently overlapping."""
    if len(lines) != len(durations):
        raise ValueError("one duration per narration line")
    spans = []
    for i, (line, dur) in enumerate(zip(lines, durations)):
        end = line.start + dur
        limit = lines[i + 1].start - gap if i + 1 < len(lines) else total
        if end > limit + 1e-9:
            raise ValueError(f"narration line {i + 1} ends at {end:.2f}s but must end by {limit:.2f}s: shorten it")
        spans.append((line.start, end))
    return spans


def synthesize_say(text: str, out_wav: Path, voice: str = "Yuna") -> bool:
    """Free development narration with macOS `say` (flagged dev-only, same as
    narration.py's local fallback). Returns False when `say` isn't available."""
    if shutil.which("say") is None:
        return False
    aiff = Path(out_wav).with_suffix(".aiff")
    r = subprocess.run(["say", "-v", voice, "-o", str(aiff), text], capture_output=True)
    if r.returncode != 0:
        return False
    conv = subprocess.run([ffmpeg_util.resolve_ffmpeg(), "-v", "error", "-y", "-i", str(aiff), "-ar", "44100", "-ac", "1", str(out_wav)], capture_output=True)
    aiff.unlink(missing_ok=True)
    if conv.returncode != 0:
        return False
    # A voice that cannot speak the language (e.g. "Flo" resolved to a non-Korean
    # variant) yields a ~20 ms empty file instead of an error: treat as failure.
    return ffmpeg_util.probe_duration_sec(out_wav) > 0.3


def _ass_time(t: float) -> str:
    cs = int(round(t * 100))
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, c = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def _highlight(text: str, words: Sequence[str]) -> str:
    for w in words:
        text = text.replace(w, f"{{\\c{ACCENT_ASS}&}}{w}{{\\r}}", 1)
    return text


def build_ass(
    duration: float,
    *,
    start_ts_ms: int,
    hours_per_sec: float,
    city_label: str,
    windows: Sequence[FootageWindow],
    chips: Sequence[tuple[float, float, str]] = (),
    narration: Sequence[tuple[NarrationLine, float, float]] = (),
    step: float = 0.5,
) -> str:
    """Overlay text. Top-left: amber forecast clock on a dark box, with the
    place chip under it. Top-right: a 'stock footage' tag while a clip is on
    screen so it can't be mistaken for current conditions. Bottom centre:
    subtitles (white, dark outline, accent-coloured keywords). Bottom-right:
    data credit."""
    f = _KOREAN_FONT_FAMILY
    header = (
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1920\nPlayResY: 1080\nWrapStyle: 2\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding\n"
        f"Style: Clock,{f},44,{ACCENT_ASS},&H000000FF,&HB4000000,&HB4000000,1,0,0,0,100,100,0,0,3,14,0,7,56,56,48,1\n"
        f"Style: Chip,{f},36,&H00FFFFFF,&H000000FF,&H96000000,&H96000000,1,0,0,0,100,100,0,0,3,12,0,7,56,56,128,1\n"
        f"Style: Tag,{f},32,&H00FFFFFF,&H000000FF,&H96000000,&H96000000,1,0,0,0,100,100,0,0,3,10,0,9,56,56,48,1\n"
        f"Style: Sub,{f},54,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,4,0,2,160,160,86,1\n"
        f"Style: Credit,{f},24,&HB4FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,2,0,3,56,56,24,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    lines: list[str] = []
    t = 0.0
    while t < duration - 1e-9:
        end = min(duration, t + step)
        label = format_forecast_label(forecast_timestamp_ms(t, start_ts_ms, hours_per_sec), city_label)
        lines.append(f"Dialogue: 1,{_ass_time(t)},{_ass_time(end)},Clock,,0,0,0,,{label}")
        t = end
    for a, b, text in chips:
        lines.append(f"Dialogue: 1,{_ass_time(a)},{_ass_time(b)},Chip,,0,0,0,,{text}")
    for w in windows:
        lines.append(f"Dialogue: 2,{_ass_time(w.start)},{_ass_time(w.start + w.length)},Tag,,0,0,0,,참고 영상 (스톡) · 현재 날씨 아님")
    for line, a, b in narration:
        lines.append(f"Dialogue: 3,{_ass_time(a)},{_ass_time(b + 0.25)},Sub,,0,0,0,,{_highlight(line.text, line.highlights)}")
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


def build_audio_graph(first_input_index: int, starts: Sequence[float]) -> str:
    """Place each narration clip at its start time and mix without ducking."""
    parts, labels = [], []
    for k, start in enumerate(starts):
        ms = int(round(start * 1000))
        parts.append(f"[{first_input_index + k}:a]adelay={ms}|{ms}[a{k}]")
        labels.append(f"[a{k}]")
    parts.append("".join(labels) + f"amix=inputs={len(starts)}:normalize=0:dropout_transition=0[aout]")
    return ";".join(parts)


def assemble(
    frames_dir: Path,
    windows: Sequence[FootageWindow],
    out_path: Path,
    *,
    ass_text: str | None = None,
    audio_clips: Sequence[tuple[Path, float]] = (),
    crf: int = 18,
) -> dict[str, Any]:
    """Encode numbered frames + footage windows (+ overlay text, narration) to mp4."""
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
        if audio_clips:
            for clip, _start in audio_clips:
                cmd += ["-i", str(Path(clip).resolve())]
            graph += ";" + build_audio_graph(1 + len(windows), [s for _c, s in audio_clips])
        cmd += ["-filter_complex", graph, "-map", "[vout]"]
        cmd += ["-map", "[aout]", "-c:a", "aac", "-b:a", "192k"] if audio_clips else ["-an"]
        cmd += ["-c:v", "libx264", "-crf", str(crf), "-pix_fmt", "yuv420p", "-r", str(FPS), out_path.name]
        result = subprocess.run(cmd, capture_output=True, text=True, cwd=out_path.parent)
        if result.returncode != 0:
            raise RuntimeError(f"ffmpeg failed (exit {result.returncode}): {result.stderr[-2000:]}")
        status.update(status="assembled", output_path=str(out_path), overlay_text=bool(ass_name), narration_clips=len(audio_clips))
    except Exception as exc:  # noqa: BLE001 - best-effort layer, same contract as editor.py
        logger.warning("Prototype assembly failed: %s", exc)
        status["error"] = f"{type(exc).__name__}: {exc}"
    return status
