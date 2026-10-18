"""Assembles the final auto-edited video (spec section 12 "자동 편집").

Turns what earlier pipeline stages already produced - shotlist.json's planned
scenes, whatever real files exist in windy/, stock/, ai/, plus the narration
audio and captions.srt from narration.py/subtitles.py - into one
output/{city}/{date}/final/output.mp4.

Design choices (see the phase-1 plan for full rationale):
  - Scene durations from shotlist.json are proportionally rescaled so the
    total video length always matches the *actual* narration length exactly.
    shotlist.json's fixed 6/5/5/5s scene durations don't track the real
    narration length (which depends on the generated script) - narration
    duration is the source of truth once TTS has run.
  - A scene whose planned source (stock footage not yet supplied, an
    AI-generated clip not yet available) isn't on disk yet gets a
    placeholder title card instead of being skipped, so the pipeline always
    produces one complete video and the gap is visible in the output itself
    instead of silently missing.
  - 1280x720 (16:9), matching windy_capture.py's capture resolution.
"""

from __future__ import annotations

import logging
import os
import subprocess
from pathlib import Path
from typing import Any, Optional

from . import ffmpeg_util

logger = logging.getLogger(__name__)

_RESOLUTION = (1280, 720)
_FPS = 25
_MIN_SCENE_SEC = 1.0
_PLACEHOLDER_BG = "0x1b2838"

# First existing entry wins. macOS ships Apple SD Gothic Neo; common Linux
# installs carry Noto Sans CJK at one of these paths. If none exist, burned-in
# Korean text (drawtext placeholder labels, subtitles) is skipped rather than
# crashing - the video still gets produced, just without that text.
_KOREAN_FONT_CANDIDATES = [
    Path("/System/Library/Fonts/AppleSDGothicNeo.ttc"),
    Path("/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc"),
    Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
]
_KOREAN_FONT_FAMILY = "Apple SD Gothic Neo"


def _korean_font_path() -> Optional[Path]:
    for candidate in _KOREAN_FONT_CANDIDATES:
        if candidate.exists():
            return candidate
    return None


def _escape_drawtext(text: str) -> str:
    return text.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def resolve_scene_source(scene: dict[str, Any], out_dir: Path, stock_files: list[Path]) -> Optional[Path]:
    """Find the real file for a scene, if one exists yet.

    `stock_files` is a shared, mutable pool of files sitting in stock/ - each
    stock-type scene claims and removes one, first-registered first-served.
    (Full Gemini-tagged matching per spec section 11 is future work; POC 01
    only has the registration stub in stock_tagger.py, so there's no
    metadata yet to match against.)
    """
    source_type = scene["source_type"]
    if source_type == "windy":
        candidate = out_dir / "windy" / "shot01.mp4"
        return candidate if candidate.exists() else None
    if source_type == "ai":
        # Same ai/{scene_id}.mp4 convention regardless of which fulfillment
        # path produced it - flow_veo.py's Veo call, a human following
        # manual_intervention_manifest.json, or higgsfield_shots.py's
        # manifest (primary path per GPT/PD review 2026-10-02). No branching
        # needed here: whichever file lands at this path wins.
        candidate = out_dir / "ai" / f"{scene['scene_id']}.mp4"
        return candidate if candidate.exists() else None
    if source_type == "stock":
        return stock_files.pop(0) if stock_files else None
    return None  # "map" or anything else: no source implemented yet


def _rescaled_durations(scenes: list[dict[str, Any]], narration_duration_sec: float) -> list[float]:
    total = sum(s["duration_sec"] for s in scenes) or 1
    scale = narration_duration_sec / total
    return [max(_MIN_SCENE_SEC, s["duration_sec"] * scale) for s in scenes]


def _build_input_args(source: Optional[Path], duration: float) -> list[str]:
    if source is not None:
        # -stream_loop before -i: loop the (possibly shorter) source file
        # indefinitely; -t before -i: input-side duration cap. Together this
        # makes any real source file - a 15s windy capture, a short stock
        # clip - fill exactly the scene's rescaled duration.
        return ["-stream_loop", "-1", "-t", f"{duration:.3f}", "-i", str(source)]
    w, h = _RESOLUTION
    return ["-f", "lavfi", "-i", f"color=c={_PLACEHOLDER_BG}:s={w}x{h}:d={duration:.3f}"]


def _build_scene_filter(index: int, source: Optional[Path], scene: dict[str, Any]) -> str:
    w, h = _RESOLUTION
    chain = (
        f"[{index}:v]scale={w}:{h}:force_original_aspect_ratio=decrease,"
        f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,fps={_FPS}"
    )
    if source is None:
        font = _korean_font_path()
        if font is not None:
            label = _escape_drawtext(f"소스 준비 필요: {scene['description']}")
            chain += (
                f",drawtext=fontfile={font}:text='{label}':fontsize=36:fontcolor=white:"
                f"x=(w-text_w)/2:y=(h-text_h)/2:line_spacing=8"
            )
    return chain + f"[v{index}]"


def assemble_final_video(
    shotlist: dict[str, Any],
    out_dir: Path,
    narration_path: Path,
    captions_path: Path,
    output_path: Path,
) -> dict[str, Any]:
    """Render `output_path` from shotlist scenes + narration + captions.

    Never raises for ffmpeg-layer failures; returns a status dict instead so
    the pipeline can report the failure and keep going - same contract as
    windy_capture.capture_windy_video / flow_veo.attempt_veo_generation.
    """
    # Resolve to absolute up front: the ffmpeg subprocess below runs with a
    # different cwd (so the subtitles filter can reference captions.srt by a
    # short relative name), so any relative path here must be made absolute
    # against *this* process's cwd first, not left to be resolved later
    # against the wrong directory.
    out_dir = Path(out_dir).resolve()
    narration_path = Path(narration_path).resolve()
    captions_path = Path(captions_path).resolve()
    output_path = Path(output_path).resolve()

    status: dict[str, Any] = {
        "status": "failed",
        "output_path": None,
        "narration_duration_sec": None,
        "sources_used": [],
        "error": None,
    }

    try:
        narration_duration = ffmpeg_util.probe_duration_sec(narration_path)
        status["narration_duration_sec"] = narration_duration

        scenes = shotlist["scenes"]
        durations = _rescaled_durations(scenes, narration_duration)

        stock_dir = out_dir / "stock"
        stock_files = sorted(stock_dir.glob("*.mp4")) if stock_dir.exists() else []
        sources = [resolve_scene_source(scene, out_dir, stock_files) for scene in scenes]
        status["sources_used"] = [
            {"scene_id": s["scene_id"], "source": str(src) if src else None, "duration_sec": round(dur, 2)}
            for s, src, dur in zip(scenes, sources, durations)
        ]
        status["placeholder_count"] = sum(1 for s in sources if s is None)

        input_args: list[str] = []
        per_scene_filters: list[str] = []
        for i, (source, duration, scene) in enumerate(zip(sources, durations, scenes)):
            input_args += _build_input_args(source, duration)
            per_scene_filters.append(_build_scene_filter(i, source, scene))

        n = len(scenes)
        concat_filter = "".join(f"[v{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0[vcat]"
        filter_parts = per_scene_filters + [concat_filter]
        vout_label = "vcat"

        font = _korean_font_path()
        if font is not None and captions_path.exists():
            filter_parts.append(
                f"[vcat]subtitles={captions_path.name}:fontsdir={font.parent}:"
                f"force_style='FontName={_KOREAN_FONT_FAMILY},FontSize=28,PrimaryColour=&H00FFFFFF,"
                "OutlineColour=&H00000000,BorderStyle=1,Outline=2,Shadow=0,Alignment=2,MarginV=60'[vout]"
            )
            vout_label = "vout"

        narration_input_index = n
        input_args += ["-i", str(narration_path)]

        output_path.parent.mkdir(parents=True, exist_ok=True)
        # Run with cwd = captions.srt's directory and reference it (and the
        # output) by relative path, so the subtitles filter's colon-delimited
        # option string never has to deal with escaping an absolute path.
        work_dir = captions_path.parent
        rel_output = os.path.relpath(output_path, start=work_dir)

        cmd = [
            ffmpeg_util.resolve_ffmpeg(),
            "-y",
            *input_args,
            "-filter_complex",
            ";".join(filter_parts),
            "-map",
            f"[{vout_label}]",
            "-map",
            f"{narration_input_index}:a",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-shortest",
            rel_output,
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, cwd=work_dir)
        if result.returncode != 0:
            raise RuntimeError(f"ffmpeg assembly failed (exit {result.returncode}): {result.stderr[-2000:]}")

        status["status"] = "assembled"
        status["output_path"] = str(output_path)

    except Exception as exc:  # noqa: BLE001 - best-effort assembly layer, mirrors windy_capture/flow_veo
        logger.warning("Final video assembly failed: %s", exc)
        status["status"] = "failed"
        status["error"] = f"{type(exc).__name__}: {exc}"

    return status


def write_assembly_status(status: dict[str, Any], final_dir: Path) -> Path:
    import json

    status_path = Path(final_dir) / "assembly_status.json"
    status_path.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    return status_path
