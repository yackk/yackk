# Weather Studio — POC 01

Given a city, automatically prepare the data and screen sources needed for a
weather travel video — stops short of narration/editing/final mp4 (see
`CLAUDE_CODE_TASK_01_POC.md` task brief and `PRODUCT_SPEC.md` section 4).

See `ARCHITECTURE.md` for technical decisions (backend language, layout,
known limitations) and `CHANGELOG.md` for what was built and why, including
the Windy capture method and the Flow/Veo feasibility research.

## Setup

```bash
pip install -e ".[dev]"
python -m playwright install chromium   # or point WINDY_CHROMIUM at a system browser
# ffmpeg must be on PATH (apt install ffmpeg / brew install ffmpeg)
```

## Run

```bash
python scripts/run_poc01.py --city Tokyo
```

Produces:

```
output/Tokyo/{date}/
  weather.json
  script.txt
  shotlist.json
  windy/
    shot01.mp4              # or capture_status.json noting why capture failed
  stock/                    # PD drops pre-licensed stock clips here manually
    stock_assets.db          # registered but not yet Gemini-analyzed
  ai/
    scene_03.mp4              # if Veo API credentials were configured
    manual_intervention_manifest.json  # otherwise: prompts for manual Flow generation
```

## Test

```bash
pytest tests/ -v
```

21 tests, no live network required — Windy/weather/Veo calls are validated
against local fixtures and injected fakes (see `ARCHITECTURE.md` "Testing
strategy" for why, and what still needs a live-network smoke test before
production use).
