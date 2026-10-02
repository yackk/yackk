"""POC 01 + phase 1 orchestrator: city -> finished draft video.

Produces the structure defined in spec section 4 / the task brief, plus the
phase-1 additions (narration, subtitles, final auto-edit) from spec
section 12:

    /output/{city}/{date}/
      weather.json
      script.txt
      shotlist.json
      windy/shot01.mp4 (+ capture_status.json)
      stock/ (+ stock_assets.db)
      ai/ (+ manual_intervention_manifest.json when Veo isn't callable,
           + higgsfield_manifest.json as an additional fulfillment option)
      narration.wav
      captions.srt
      final/output.mp4 (+ assembly_status.json)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Callable, Optional

from . import editor, flow_veo, higgsfield_shots, narration as narration_mod, script as script_mod
from . import shotlist as shotlist_mod, stock_tagger, subtitles, weather as weather_mod
from .windy_capture import capture_windy_video, write_capture_status

logger = logging.getLogger(__name__)


@dataclass
class Poc01Result:
    city: str
    output_dir: Path
    weather: dict[str, Any]
    script: str
    shotlist: dict[str, Any]
    windy_status: dict[str, Any]
    stock_registered: list[dict]
    ai_results: list[dict] = field(default_factory=list)
    narration_status: dict[str, Any] = field(default_factory=dict)
    final_status: dict[str, Any] = field(default_factory=dict)


def run_poc01(
    city: str = "Tokyo",
    output_root: Path = Path("output"),
    *,
    run_date: Optional[date] = None,
    windy_duration_sec: int = 8,
    windy_target_url: Optional[str] = None,
    weather_http_get: Optional[Callable] = None,
    veo_client_factory: Optional[Callable] = None,
    narration_http_post: Optional[Callable] = None,
) -> Poc01Result:
    run_date = run_date or date.today()
    out_dir = Path(output_root) / city / run_date.isoformat()
    windy_dir = out_dir / "windy"
    stock_dir = out_dir / "stock"
    ai_dir = out_dir / "ai"
    final_dir = out_dir / "final"
    for d in (out_dir, windy_dir, stock_dir, ai_dir, final_dir):
        d.mkdir(parents=True, exist_ok=True)

    logger.info("[1/9] Fetching weather for %s", city)
    weather_data = weather_mod.write_weather_json(city, out_dir / "weather.json", http_get=weather_http_get)

    logger.info("[2/9] Generating script")
    script_text = script_mod.write_script_txt(weather_data, out_dir / "script.txt")

    logger.info("[3/9] Generating shot list")
    shotlist_data = shotlist_mod.write_shotlist_json(weather_data, script_text, out_dir / "shotlist.json")

    logger.info("[4/9] Capturing Windy video")
    windy_status = capture_windy_video(
        city,
        windy_dir / "shot01.mp4",
        target_url=windy_target_url,
        duration_sec=windy_duration_sec,
    )
    write_capture_status(windy_status, windy_dir)
    if windy_status["status"] != "captured":
        logger.warning("Windy capture did not succeed: %s", windy_status.get("error"))

    logger.info("[5/9] Registering stock assets (no auto-download)")
    stock_registered = stock_tagger.scan_stock_folder(stock_dir, out_dir / "stock_assets.db")

    logger.info("[6/9] Attempting Flow/Veo AI shot generation")
    ai_results = flow_veo.generate_ai_shots(shotlist_data, ai_dir, client_factory=veo_client_factory)
    # Additive, not a replacement: writes higgsfield_manifest.json alongside
    # flow_veo's own manifest, but only for "ai" scenes flow_veo didn't
    # already fill - a second fulfillment option, not a duplicate request
    # (see higgsfield_shots.py docstring).
    generated_scene_ids = {r["scene_id"] for r in ai_results if r["status"] == "generated"}
    unfilled_scenes = [s for s in shotlist_data["scenes"] if s["scene_id"] not in generated_scene_ids]
    higgsfield_shots.write_higgsfield_manifest(unfilled_scenes, ai_dir)

    logger.info("[7/9] Generating narration audio")
    narration_status = narration_mod.synthesize_narration(
        script_text, out_dir / "narration.wav", http_post=narration_http_post
    )
    if narration_status["status"] == "manual_required":
        logger.warning("Narration synthesis did not succeed: %s", narration_status.get("reason"))

    logger.info("[8/9] Generating subtitles")
    if narration_status["status"] != "manual_required":
        if narration_status.get("word_timestamps"):
            subtitles.write_captions_srt_from_words(narration_status["word_timestamps"], out_dir / "captions.srt")
        else:
            subtitles.write_captions_srt(script_text, narration_status["duration_sec"], out_dir / "captions.srt")

    logger.info("[9/9] Assembling final video")
    if narration_status["status"] != "manual_required":
        final_status = editor.assemble_final_video(
            shotlist_data,
            out_dir,
            out_dir / "narration.wav",
            out_dir / "captions.srt",
            final_dir / "output.mp4",
        )
        editor.write_assembly_status(final_status, final_dir)
        if final_status["status"] != "assembled":
            logger.warning("Final video assembly did not succeed: %s", final_status.get("error"))
    else:
        final_status = {"status": "skipped", "reason": "no narration audio available"}

    return Poc01Result(
        city=city,
        output_dir=out_dir,
        weather=weather_data,
        script=script_text,
        shotlist=shotlist_data,
        windy_status=windy_status,
        stock_registered=stock_registered,
        ai_results=ai_results,
        narration_status=narration_status,
        final_status=final_status,
    )
