# CHANGELOG.md

## POC 01 (2026-08-21)

Initial implementation of POC 01: given `city="Tokyo"`, produce the material
directory defined in spec section 4 (`weather.json`, `script.txt`,
`shotlist.json`, `windy/`, `stock/`, `ai/`). Full pipeline (TTS, subtitles,
ffmpeg edit, `final/output.mp4`) is out of scope — see task brief "하지 말 것".

### Sandbox network note (applies to every finding below)

This development session's egress policy allows package registries (PyPI,
npm) but blocks general internet hosts — confirmed by direct connection
attempts to `www.windy.com` and `api.open-meteo.com`, both rejected with
`403` at the proxy layer (policy denial, not a site-side error). This means:
**no code in this POC that talks to Windy, Open-Meteo, or Google's Gemini/Veo
API has been exercised against the live service from this environment.**
Every such path was instead validated with a local stand-in (static HTML
fixture, injected fake HTTP responses, or a fake client) — see "Testing
strategy" in `ARCHITECTURE.md`. Recommend one live smoke-test run from an
unrestricted environment before this is relied on in production; see
`ARCHITECTURE.md` section 4 for the specific things to re-check.

### 1. Windy capture — video recording, not iframe embed (confirmed method)

**Method chosen:** Playwright (headless Chromium) navigates to the Windy web
app with the precipitation overlay and target coordinates; Playwright's
built-in per-context video recording (`record_video_dir`) records the session
as `.webm`; `ffmpeg` muxes it to `.mp4` (H.264/yuv420p) for downstream
compatibility with the eventual ffmpeg edit stage.

**Why not iframe embed:** ruled out per the task brief — an embedded widget is
built for live web pages, not for capture inside a headless batch pipeline,
and doesn't give control over the exact overlay/zoom/timeline state a fixed
48h precipitation shot needs.

**Verification performed:**
- Built `windy_capture.capture_windy_video()` against the real Windy URL
  scheme (`https://www.windy.com/?rain,{lat},{lon},{zoom}`), confirmed it
  fails *only* on the network layer in this sandbox (`ERR_TUNNEL_CONNECTION_FAILED`
  from the proxy, i.e. policy block — not a bug in the capture code).
- Built `fixtures/windy_mock.html`, a static page shaped like Windy's UI
  (cookie-consent banner, a `title="Play"` button, an animated canvas), and
  ran the *exact same* capture function against it. This produced a real
  playable H.264 mp4 (1280x720, ~6s for a 5s capture request, ~430KB) —
  proof the record→mux mechanism itself works end to end, independent of
  whether Windy's live DOM matches the guessed selectors.
- `tests/test_windy_capture.py` covers both the successful-capture path and
  the failure-is-reported-not-raised path (bad URL → `status: "failed"` with
  an error message, no crash, no fake output file).

**Known risk at the time of the initial commit (now resolved — see the live
verification update below):** the cookie-banner and play-button CSS selectors
in `windy_capture.py` were best-effort guesses (`title='Play'`, `.play-btn`,
etc.), not verified against Windy's actual live DOM.

**ToU note:** per the task brief, Windy's terms permit commercial use of
captured video as long as the material isn't substantially altered — not
independently re-verified here (no network access to the terms page from this
sandbox either, though the task brief already quotes the relevant clause).
Whether automated *repeated* capture trips a separate anti-scraping clause is
flagged as a low-priority follow-up, per the task brief. See the ToS update
below for a new, more concrete data point on this question.

---

### Update — 2026-08-31: live smoke test against real Windy + fixes

PR #1 was checked out and run against real internet (a separate local
session, since this sandbox still blocks `windy.com`/`api.open-meteo.com`).
Results:

- `pytest tests/ -v` — 21/21 passed unchanged.
- `python scripts/run_poc01.py --city Tokyo` — Open-Meteo call succeeded live
  (`"data_source": "open-meteo (live)"`). Windy capture reported
  `"status": "captured"` and produced a real 4.9MB mp4 — **but**
  `"played_animation": false`, confirming the guessed selectors above didn't
  match the real page.
- A follow-up live DOM inspection (same local session, browser tools) found
  the actual timeline control: `<div class="play-pause fg-yellow clickable
  svelte-ri6yto checkbox--off">` — a `<div>`, not a `<button>`, with no
  id/aria-label/title, so none of the three guessed selectors could ever have
  matched. Playing state is the presence/absence of the `checkbox--off`
  class, not something a click's success/failure tells you. The URL-based
  centering (`?rain,{lat},{lon},{zoom}`) was confirmed to work correctly with
  no search-box interaction needed. No cookie-consent banner appeared for
  that session/region (may be region/consent-state dependent — the
  best-effort dismiss logic is left in place, harmless either way).
- Windy's own community forum (linked from a scraping-tool disclaimer found
  during the same investigation) documents pressing the right-arrow key as
  the recommended way to step the timeline when the play control can't be
  driven directly — no official autoplay API exists.

**Fixed in `windy_capture.py`:**
- Replaced the three guessed selectors with the confirmed `.play-pause`
  selector, and changed state detection from "did the click raise?" to
  "is `checkbox--off` actually gone after clicking?" (`_try_play_timeline`).
- Added `_step_timeline_with_arrow_keys` as an automatic fallback when the
  play control doesn't confirm as playing, per the community-documented
  workaround. `capture_status.json` now also records `"animation_method":
  "play_button" | "arrow_keys"` so a real run's log makes clear which path
  was taken.
- Added `_perform_camera_movement`: a scripted zoom-in (wheel) + pan (drag,
  via several intermediate mouse-move steps rather than a single jump — a
  plain down/up with no movement was observed live to register as a map
  click and pop open a location weather panel, which we don't want burned
  into the recording) so captured footage isn't a static, flatly-framed map.
- `fixtures/windy_mock.html` updated to mirror the real `.play-pause`/
  `checkbox--off` structure; added `fixtures/windy_mock_no_controls.html`
  (deliberately no play control) plus a new test so the arrow-key fallback
  path is exercised for real, not just reasoned about.

**ToS finding, flagged for PD decision (not resolved here):** while
inspecting the live DOM, the disclaimer on a community Puppeteer-based Windy
scraper (`jeroentvb/wind-scrape`) claims Windy's terms of use prohibit
automated access to their content — a more concrete data point than what the
task brief originally cited. This is spec section 16 item 2. **The user
(acting as PD) reviewed this and accepted the risk to proceed with this POC**
on 2026-08-31; this is not a substitute for an actual ToS/legal review before
any production or scaled use, which is recorded here as still outstanding.

**Still not independently verified from this sandbox:** the fixes above were
validated by the reporting party (the local session), not re-run against
live Windy from here. Re-run `scripts/run_poc01.py --city Tokyo` once more
against the real site to confirm `capture_status.json` now shows
`"played_animation": true"` and `"animation_method": "play_button"` (falling
back to `"arrow_keys"` is an acceptable, not a failing, outcome) before
treating this as fully closed.

### 2. Flow/Veo automated calling — research finding

**Finding (from training knowledge, not live-verified — re-check before
relying on it):**
- **Flow** (`labs.google/flow`) is Google's creator-facing UI for directing
  Veo generations (prompt → reference → camera → motion → duration, matching
  spec section 10's exact framing). It's a web app product; it does not
  expose a public batch/automation API of its own.
- The **Veo model itself** is callable programmatically, separate from the
  Flow UI, via the Gemini API (`google-genai` SDK) or Vertex AI, as a
  long-running "generate video" operation. Access is gated (paid tier /
  allowlist) and not guaranteed for every account.

**Conclusion:** automated calling is achievable by targeting the **Veo API
directly**, not by scripting the Flow web app. `flow_veo.py` implements this
path (`attempt_veo_generation`), gated on `GEMINI_API_KEY`/`GOOGLE_API_KEY`
being configured and the optional `google-genai` package being installed.

**Fallback (manual intervention point) — used whenever the API path isn't
available:** `flow_veo.generate_ai_shots()` writes
`ai/manual_intervention_manifest.json` listing, per AI-sourced scene, the
exact cinematic prompt (already generated by `shotlist.py`, e.g. *"Tokyo rainy
street, cinematic travel footage, night neon reflections"*) and the target
file path the pipeline expects. A human opens Flow, generates the clip by
hand, saves it to that path, and a later pipeline run picks it up.

**Verified in this sandbox:** the no-credentials path, the client-failure
path, and the successful-generation path (via an injected fake client) — see
`tests/test_flow_veo.py`. The real API call shape has not been exercised
against a live Google endpoint (see `ARCHITECTURE.md` §4 item 3).

### 3. Envato stock asset tagging — skeleton only (as scoped)

Implemented per task brief item 3 ("구조의 뼈대만 우선 구현"): `stock_tagger.py`
scans a `stock/` folder for pre-downloaded video files (no download logic
exists — matches spec section 11's "자동 다운로드 없음"), registers each as a
row in a SQLite DB (`stock_assets.db`) with the metadata schema from spec
section 11 (`location, weather, time_of_day, shot_type, mood, has_people,
travel_score`), and exposes `update_asset_metadata()` / `get_matching_assets()`
for the next phase to build on. `analyze_with_gemini()` is an explicit
`NotImplementedError` stub — Gemini integration is next-phase work, not POC 01.

### 4. Backend language decision recorded

Python, chosen on video-processing library maturity. Full reasoning in
`ARCHITECTURE.md` §1 (resolves spec section 16, item 6).

### Test coverage

21 tests across 6 files (`pytest tests/ -v`), all passing:
`test_weather.py`, `test_script.py`, `test_shotlist.py`,
`test_windy_capture.py` (real Playwright+ffmpeg run against a local fixture),
`test_flow_veo.py`, `test_stock_tagger.py`, plus one end-to-end
`test_pipeline.py` asserting the full spec-section-4 output structure.

### Not done (explicitly out of scope per task brief)

- YouTube auto-upload
- Multi-city batch processing
- Full auto-edit / `final/output.mp4` rendering
