"""Render the 30 s Windy motion prototype: scripted camera -> frames -> mp4.

    python scripts/make_windy_prototype.py [--out output/windy_motion_prototype/<run>]
                                           [--skip-capture]   # re-assemble from existing frames

Zero cost: no paid API calls. Footage is the two stock clips already in
~/Downloads (preview files with a watermark: testing only, never publish), and
narration is macOS `say` (development voice).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from weather_studio import ffmpeg_util  # noqa: E402
from weather_studio import windy_director as wd  # noqa: E402
from weather_studio import windy_prototype as wp  # noqa: E402

DOWNLOADS = Path.home() / "Downloads"

# Edited after watching the captured frames so every claim matches what is on
# screen (forecast clock starts 10/19 06:00 and runs 1.5 h per second).
NARRATION: list[wp.NarrationLine] = [
    wp.NarrationLine(0.2, "월요일 아침부터 이틀간, 비구름의 움직임입니다.", highlights=("비구름",)),
    wp.NarrationLine(4.1, "일본 열도 위로 비구름이 지나갑니다.", highlights=("비구름",)),
    wp.NarrationLine(6.9, "간토 지방, 도쿄 주변으로 좁혀 봅니다.", highlights=("도쿄",)),
    wp.NarrationLine(10.4, "시부야 거리는 참고 영상이며 현재 날씨가 아닙니다.", highlights=("참고 영상",)),
    wp.NarrationLine(16.2, "다시 도쿄만과 가나가와 방면으로 넓혀 봅니다.", highlights=("도쿄만",)),
    wp.NarrationLine(22.0, "아키하바라 일대, 시간대별 비구름 변화입니다.", highlights=("비구름",)),
    wp.NarrationLine(27.0, "예보 시각은 왼쪽 위 시계를 확인하세요.", highlights=("시계",)),
]


def build_narration(out: Path, total: float):
    if not NARRATION:
        return [], []
    clips, durations = [], []
    for i, line in enumerate(NARRATION):
        wav = out / "narration" / f"line_{i:02d}.wav"
        wav.parent.mkdir(parents=True, exist_ok=True)
        if not wp.synthesize_say(line.text, wav):
            print("no macOS `say` voice available: narration skipped", file=sys.stderr)
            return [], []
        clips.append((wav, line.start))
        durations.append(ffmpeg_util.probe_duration_sec(wav))
    spans = wp.place_narration(NARRATION, durations, total=total)
    return clips, [(line, a, b) for line, (a, b) in zip(NARRATION, spans)]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="output/windy_motion_prototype/2026-10-16-v4")
    ap.add_argument("--shibuya", default=str(next(DOWNLOADS.glob("*Traffic Tokyo Japan Shibuya*"), "")))
    ap.add_argument("--city-life", default=str(next(DOWNLOADS.glob("*City Tokyo Japan Life*"), "")))
    ap.add_argument("--skip-capture", action="store_true", help="reuse frames already in <out>/frames")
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
            fps=wp.FPS, size=wp.SIZE, hours_per_sec=wp.HOURS_PER_SEC, on_progress=progress,
            overlay_schedule=wp.OVERLAY_SCHEDULE, start_offset_hours=wp.START_OFFSET_HOURS,
        )
        out.mkdir(parents=True, exist_ok=True)
        wd.write_status(cap, status_path)
        if cap["status"] != "captured":
            print(json.dumps(cap, ensure_ascii=False, indent=2))
            return 1

    clips, narration = build_narration(out, path.duration)
    ass = wp.build_ass(
        path.duration, start_ts_ms=int(cap["start_timestamp_ms"]), hours_per_sec=wp.HOURS_PER_SEC,
        city_label="도쿄", windows=windows, chips=wp.REGION_CHIPS, narration=narration,
    )
    result = wp.assemble(frames, windows, out / "prototype_30s.mp4", ass_text=ass, audio_clips=clips)
    print(json.dumps({"capture": {k: cap[k] for k in ("status", "frames", "seconds_elapsed")}, "assembly": result}, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "assembled" else 1


if __name__ == "__main__":
    raise SystemExit(main())
