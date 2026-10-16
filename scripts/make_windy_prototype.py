"""Render the 30 s Windy motion prototype: scripted camera -> frames -> mp4.

    python scripts/make_windy_prototype.py [--out output/windy_motion_prototype/2026-10-16]
                                           [--skip-capture] [--fps 30]

Zero cost: no paid API calls; only the two licensed stock clips already in
~/Downloads are used as footage.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from weather_studio import windy_director as wd  # noqa: E402
from weather_studio import windy_prototype as wp  # noqa: E402

DOWNLOADS = Path.home() / "Downloads"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="output/windy_motion_prototype/2026-10-16")
    ap.add_argument("--shibuya", default=str(next(DOWNLOADS.glob("*Traffic Tokyo Japan Shibuya*"), "")))
    ap.add_argument("--city-life", default=str(next(DOWNLOADS.glob("*City Tokyo Japan Life*"), "")))
    ap.add_argument("--skip-capture", action="store_true", help="reuse frames already in <out>/frames")
    ap.add_argument("--hours-per-sec", type=float, default=1.5)
    args = ap.parse_args()

    out = Path(args.out).resolve()
    frames = out / "frames"
    path = wp.default_path()
    windows = wp.default_windows(Path(args.shibuya), Path(args.city_life))
    for w in windows:
        if not w.path.exists():
            print(f"missing footage: {w.path}", file=sys.stderr)
            return 2

    status_path = out / "capture_status.json"
    if args.skip_capture:
        cap = json.loads(status_path.read_text(encoding="utf-8"))
    else:
        t0 = time.time()

        def progress(done: int, total: int) -> None:
            if done % 30 == 0 or done == total:
                print(f"frame {done}/{total}  ({time.time() - t0:.0f}s)", flush=True)

        first = path.state_at(0)
        cap = wd.capture_continuous_session(
            path, frames, start_lat=first.lat, start_lon=first.lon, start_zoom=first.zoom,
            fps=wp.FPS, size=wp.SIZE, hours_per_sec=args.hours_per_sec, on_progress=progress,
            overlay_schedule=wp.OVERLAY_SCHEDULE,
        )
        out.mkdir(parents=True, exist_ok=True)
        wd.write_status(cap, status_path)
        if cap["status"] != "captured":
            print(json.dumps(cap, ensure_ascii=False, indent=2))
            return 1

    ass = wp.build_ass(
        path.duration, start_ts_ms=int(cap["start_timestamp_ms"]), hours_per_sec=args.hours_per_sec,
        city_label="도쿄", windows=windows,
    )
    result = wp.assemble(frames, windows, out / "prototype_30s.mp4", ass_text=ass)
    print(json.dumps({"capture": {k: cap[k] for k in ("status", "frames", "seconds_elapsed")}, "assembly": result}, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "assembled" else 1


if __name__ == "__main__":
    raise SystemExit(main())
