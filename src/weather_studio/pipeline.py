"""POC 01 orchestrator: city -> prepared material directory.

Produces exactly the structure defined in spec section 4 / the task brief:

    /output/{city}/{date}/
      weather.json
      script.txt
      shotlist.json
      windy/shot01.mp4 (+ capture_status.json)
      stock/ (+ stock_assets.db)
      ai/ (+ manual_intervention_manifest.json when Veo isn't callable)

Deliberately stops there - no TTS, no subtitles, no ffmpeg edit, no final/
output.mp4. Those are later pipeline stages (spec section 12), out of scope
per the task brief's "하지 말 것" list.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Callable, Optional

from . import flow_veo, script as script_mod, shotlist as shotlist_mod, stock_tagger, weather as weather_mod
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


def run_poc01(
    city: str = "Tokyo",
    output_root: Path = Path("output"),
    *,
    run_date: Optional[date] = None,
    windy_duration_sec: int = 8,
    windy_target_url: Optional[str] = None,
    weather_http_get: Optional[Callable] = None,
    veo_client_factory: Optional[Callable] = None,
) -> Poc01Result:
    run_date = run_date or date.today()
    out_dir = Path(output_root) / city / run_date.isoformat()
    windy_dir = out_dir / "windy"
    stock_dir = out_dir / "stock"
    ai_dir = out_dir / "ai"
    for d in (out_dir, windy_dir, stock_dir, ai_dir):
        d.mkdir(parents=True, exist_ok=True)

    logger.info("[1/6] Fetching weather for %s", city)
    weather_data = weather_mod.write_weather_json(city, out_dir / "weather.json", http_get=weather_http_get)

    logger.info("[2/6] Generating script")
    script_text = script_mod.write_script_txt(weather_data, out_dir / "script.txt")

    logger.info("[3/6] Generating shot list")
    shotlist_data = shotlist_mod.write_shotlist_json(weather_data, script_text, out_dir / "shotlist.json")

    logger.info("[4/6] Capturing Windy video")
    windy_status = capture_windy_video(
        city,
        windy_dir / "shot01.mp4",
        target_url=windy_target_url,
        duration_sec=windy_duration_sec,
    )
    write_capture_status(windy_status, windy_dir)
    if windy_status["status"] != "captured":
        logger.warning("Windy capture did not succeed: %s", windy_status.get("error"))

    logger.info("[5/6] Registering stock assets (no auto-download)")
    stock_registered = stock_tagger.scan_stock_folder(stock_dir, out_dir / "stock_assets.db")

    logger.info("[6/6] Attempting Flow/Veo AI shot generation")
    ai_results = flow_veo.generate_ai_shots(shotlist_data, ai_dir, client_factory=veo_client_factory)

    return Poc01Result(
        city=city,
        output_dir=out_dir,
        weather=weather_data,
        script=script_text,
        shotlist=shotlist_data,
        windy_status=windy_status,
        stock_registered=stock_registered,
        ai_results=ai_results,
    )
