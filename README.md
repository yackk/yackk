# Weather Studio

Given a city, automatically produce a draft travel-weather video: weather
data → narration script → shot plan → source video (Windy capture / stock /
AI b-roll) → TTS narration → subtitles → auto-edited `final/output.mp4`.

See `ARCHITECTURE.md` for technical decisions (backend language, project
layout, known limitations) and `CHANGELOG.md` for what was built, when, and
why — including the Windy capture method, the Flow/Veo vs Higgsfield
decision, and the narration/phrase-bank design.

## Setup

```bash
pip install -e ".[dev]"
python -m playwright install chromium
```

ffmpeg is handled for you: `imageio-ffmpeg` (installed by the `dev` extra
above) is preferred over any system `ffmpeg` on PATH, specifically because a
system install may be missing `libass`/`libx264` and silently break subtitle
burn-in or video encoding (see `ARCHITECTURE.md` §4 for a real regression
this caused). No system ffmpeg install needed.

Narration needs a Typecast API key (`.env`, git-ignored):

```
TYPECAST_API_KEY=...
TYPECAST_VOICE_ID=...   # optional, defaults to a known-good voice
```

Without a key, narration falls back to macOS's `say` command on Darwin
(dev/test only, flagged `generated_local_dev` - never mistaken for real
narration), or a manual-intervention manifest otherwise. See `narration.py`.

Place/attraction recommendations (`attractions.py`) need
`GOOGLE_PLACES_API_KEY` in `.env` - not yet wired into the pipeline (no key
configured as of this writing).

## Run

```bash
python scripts/run_poc01.py --city Tokyo --verbose
```

Produces:

```
output/Tokyo/{date}/
  weather.json        # near-term 48h block + daily[15] + periods (this_week/next_week/highlights)
  script.txt          # narration: 이번주/다음주/하이라이트 + phrase-bank travel tip
  shotlist.json        # per-scene source plan (windy/stock/ai), AI_DIRECTOR rules
  narration.wav         # TTS (+ word-level timestamps, when Typecast provides them)
  captions.srt            # synced to word timestamps when available, else proportional estimate
  windy/
    shot01.mp4              # or capture_status.json noting why capture failed
  stock/                    # PD drops pre-licensed stock clips here manually
    stock_assets.db          # registered but not yet Gemini-analyzed
  ai/
    {scene_id}.mp4             # once a fulfillment path below has run
    higgsfield_manifest.json     # PRIMARY: prompt/model/params for Higgsfield (MCP session or by hand)
    manual_intervention_manifest.json  # fallback: prompts for manual Flow/Veo generation
  final/
    output.mp4                   # auto-edited final video
    assembly_status.json
```

A scene whose source isn't on disk yet gets a "소스 준비 필요" placeholder
card instead of being skipped, so `final/output.mp4` always gets produced.

## Test

```bash
pytest tests/ -v
```

105 tests, no live network or paid API calls required — Windy/weather/Veo/
Typecast/Places/Higgsfield calls are all validated against local fixtures
and injected fakes (see `ARCHITECTURE.md` "Testing strategy" for why, and
what still needs a live-network smoke test before production use; most of
the live-call shapes have in fact already been smoke-tested manually - see
`CHANGELOG.md`).
