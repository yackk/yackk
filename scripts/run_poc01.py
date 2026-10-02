#!/usr/bin/env python3
"""CLI entrypoint for Weather Studio POC 01.

Usage:
    python scripts/run_poc01.py --city Tokyo
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from weather_studio.pipeline import run_poc01  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Weather Studio POC 01 for a single city.")
    parser.add_argument("--city", default="Tokyo", help="City name (must be in config.CITY_COORDS)")
    parser.add_argument("--output-dir", default="output", help="Root output directory")
    parser.add_argument("--windy-duration", type=int, default=8, help="Seconds of Windy footage to record")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO if not args.verbose else logging.DEBUG, format="%(levelname)s %(name)s: %(message)s")

    result = run_poc01(city=args.city, output_root=Path(args.output_dir), windy_duration_sec=args.windy_duration)

    print(f"\nPOC 01 complete for {result.city}")
    print(f"  Output dir : {result.output_dir}")
    print(f"  Windy      : {result.windy_status['status']}")
    print(f"  Stock      : {len(result.stock_registered)} newly registered asset(s)")
    print(f"  AI (Veo)   : {len(result.ai_results)} scene(s) attempted -> "
          f"{sum(1 for r in result.ai_results if r['status'] == 'generated')} generated, "
          f"{sum(1 for r in result.ai_results if r['status'] == 'manual_required')} need manual generation")
    print(f"  Narration  : {result.narration_status['status']}"
          + (f" ({result.narration_status['method']}, {result.narration_status['duration_sec']:.1f}s)"
             if result.narration_status.get("method") else ""))
    print(f"  Final video: {result.final_status['status']}"
          + (f" -> {result.final_status['output_path']}" if result.final_status.get("output_path") else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
