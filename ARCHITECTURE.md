# ARCHITECTURE.md — Weather Studio POC 01

This document records the technical decisions made for POC 01, per spec
section 15 ("기획 변경 시 이 문서들을 먼저 갱신"). It resolves two items from
spec section 16's 미확정 항목 list: #6 (backend language) and informs #2/#3
(Windy ToS / Flow-Veo feasibility — full findings in `CHANGELOG.md`).

## 1. Backend language: **Python**, not TypeScript/Node

Spec section 3 delegates this choice to Claude Code, on the stated criterion
of **video-processing library maturity**. Decision: **Python**.

| Criterion | Python | TypeScript / Node |
|---|---|---|
| Video/image processing (ffmpeg wrappers, frame analysis, format conversion) | `ffmpeg-python`, `moviepy`, `opencv-python`, `Pillow` — mature, widely used in production media pipelines | `fluent-ffmpeg`, `node-canvas` — thinner wrappers, smaller ecosystems, slower maintenance cadence |
| Browser automation (Windy capture) | Playwright for Python — first-class, feature-complete | Playwright for Node — also first-class | 
| Future Gemini integration (spec section 11 asset tagging, section 10 prompt optimization) | `google-genai` is Google's primary/most-documented SDK surface | Also has a JS SDK, but Python is where most current Gemini video/multimodal sample code and docs live | 
| DB / subprocess / filesystem (SQLite, ffmpeg CLI, path handling) | Covers everything POC 01 needs via the standard library (`sqlite3`, `subprocess`, `pathlib`) | Needs additional packages (`better-sqlite3`, etc.) for the same coverage |
| Eventual review-UI backend (spec section 13) | FastAPI — explicitly named as the Python option in spec section 3 | Express/Nest — equally viable, no clear edge |

Playwright itself is a wash (equally mature on both sides) — the deciding
factors are the video-processing libraries and the fact that the *next* POC
phase (Gemini-based asset analysis, spec section 11; Veo prompt optimization,
section 10) is Python-first in tooling and documentation. Keeping the whole
pipeline in one language avoids a Python/TypeScript split where analysis code
and pipeline code would otherwise live in different runtimes.

**Trade-off acknowledged:** Node/TypeScript gives stronger async I/O
ergonomics and compile-time type safety out of the box. Mitigation: this
codebase uses type hints throughout (`from __future__ import annotations` +
full annotations); adding `mypy` is a cheap follow-up if static checking
becomes valuable, without needing a language change.

## 2. Project layout

```
src/weather_studio/
  config.py          # city coordinates, shared constants
  weather.py          # weather.json (Open-Meteo fetch + offline fallback)
  script.py            # script.txt generator
  shotlist.py          # shotlist.json generator (AI_DIRECTOR source-selection logic)
  windy_capture.py     # Windy video capture: Playwright record + ffmpeg mux
  flow_veo.py           # Veo API attempt + manual-intervention fallback
  stock_tagger.py       # Envato stock asset registration + metadata DB skeleton
  narration.py           # TTS narration: Typecast API -> macOS `say` dev fallback -> manual manifest
  subtitles.py            # captions.srt generation, timed proportionally to narration length
  editor.py                # final auto-edit: rescale scene durations, placeholder cards, ffmpeg assembly
  ffmpeg_util.py            # shared ffmpeg binary resolution (system PATH -> imageio-ffmpeg) + duration probing
  _dotenv.py                # minimal .env loader (TYPECAST_API_KEY etc, never committed)
  pipeline.py                 # orchestrates all of the above into run_poc01()
  data/offline_tokyo.json  # bundled offline weather sample (see CHANGELOG.md)
scripts/run_poc01.py    # CLI entrypoint
fixtures/windy_mock.html  # local stand-in for windy.com, used by tests (see CHANGELOG.md)
tests/                  # pytest suite, one file per module + one pipeline integration test
```

## 3. Data flow (POC 01 + phase 1: narration/editing)

```
city="Tokyo"
  -> weather.py:fetch_weather()        -> weather.json
  -> script.py:generate_script()       -> script.txt
  -> shotlist.py:generate_shotlist()   -> shotlist.json  (assigns source_type per AI_DIRECTOR rules)
  -> windy_capture.py:capture_windy_video()  -> windy/shot01.mp4 (+ capture_status.json)
  -> stock_tagger.py:scan_stock_folder()     -> stock/ registered into SQLite (no download)
  -> flow_veo.py:generate_ai_shots()         -> ai/{scene_id}.mp4 or manual_intervention_manifest.json
  -> narration.py:synthesize_narration()     -> narration.wav
  -> subtitles.py:write_captions_srt()       -> captions.srt (timed to narration.wav's real duration)
  -> editor.py:assemble_final_video()        -> final/output.mp4 (+ assembly_status.json)
```

`editor.py` is where the pieces above actually get reconciled: shotlist.json's
scene durations are proportionally rescaled to match narration.wav's real
length (they don't track it natively — see CHANGELOG.md), and any scene whose
planned source file isn't on disk yet (stock footage not supplied, an AI clip
not generated) gets a "소스 준비 필요" placeholder card instead of being
skipped, so the pipeline always produces one complete video.

No YouTube upload, no multi-city batch, no news-driven topic selection, no
publish scheduling yet — those remain future phases per PRODUCT_SPEC.md.

## 4. Known limitations / assumptions to verify before production use

These exist because this development sandbox's egress policy allows package
registries (PyPI, npm) but blocks general internet hosts (`windy.com`,
`api.open-meteo.com`, Google's Gemini API host) — see `CHANGELOG.md` for the
full note. None of this is a design choice; it's what could and couldn't be
verified live from here:

1. **Windy DOM selectors** (`_COOKIE_ACCEPT_SELECTORS`, `_TIMELINE_PLAY_SELECTORS`
   in `windy_capture.py`) are best-effort guesses, unverified against the live
   site. Run one real capture against `https://www.windy.com` from an
   unrestricted environment and adjust selectors before relying on
   `played_animation` in production.
2. **Windy URL scheme** (`?rain,{lat},{lon},{zoom}`) follows Windy's documented
   URL-embedding convention but hasn't been loaded live in this sandbox.
3. **Veo API call shape** in `flow_veo.py` (`generate_videos(...)`,
   `wait_and_get_bytes(...)`) reflects training-knowledge understanding of the
   `google-genai` SDK, not a live-tested call. Confirm current method names
   against Google's docs, and confirm the account actually has Veo
   API/quota access (it's gated), before depending on the "generated" path
   working automatically end to end.
4. **Automated large-scale Windy capture and Terms of Use**: the task brief
   already notes commercial video capture is permitted if the material isn't
   substantially altered; whether *automated, repeated* capture specifically
   trips a separate anti-scraping clause was flagged as low-priority-recheck
   and has not been independently re-verified here.
5. **`narration.py`'s macOS `say` fallback is dev/test-only.** It only
   activates on Darwin with `say` on PATH, and is flagged
   `generated_local_dev` in the status dict specifically so it's never
   mistaken for real narration - it exists so the rest of the pipeline
   (subtitles, editing) can be exercised without a Typecast key configured
   yet, not as a production path. On Linux/CI with no `TYPECAST_API_KEY`,
   narration falls through to the manual-intervention manifest instead.

## 5. Testing strategy

Live network calls (Windy, Open-Meteo, Gemini/Veo) are not reachable from this
sandbox, so:
- `weather.py` accepts an injectable `http_get`; tests exercise both the
  success-parsing path (fake response) and the offline-fallback path (forced
  connection error) — the real Open-Meteo call is only exercised in
  production.
- `windy_capture.py` accepts an injectable `target_url`; tests point it at
  `fixtures/windy_mock.html`, a local page shaped like Windy's UI (cookie
  banner + "Play" button + animated canvas), so the actual Playwright
  video-recording and ffmpeg-mux code paths run for real, unmocked — only the
  target site is swapped.
- `flow_veo.py` accepts an injectable `client_factory`; tests cover
  no-credentials, client-failure, and successful-generation paths without
  ever calling a real Google endpoint.
- `stock_tagger.py` needs no network at all and is tested directly.
- `narration.py` accepts an injectable `http_post`; tests cover no-key,
  API-failure, non-200-response, and successful-generation paths, plus a
  Darwin-only test of the real `say` fallback - never calling the real
  Typecast endpoint.
- `subtitles.py` and `editor.py`'s duration/scaling logic need no network and
  are tested directly; `editor.py`'s ffmpeg assembly tests run the real
  ffmpeg filter graph (concat + placeholder cards + subtitle burn-in)
  against small generated fixtures.
- `pipeline.py` has one end-to-end test wiring all of the above together and
  asserting the full material + narration + final-video directory structure
  gets created, with a fake `narration_http_post` so it never calls a real
  paid API.
