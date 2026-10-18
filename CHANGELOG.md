# CHANGELOG.md

## Windy motion prototype (2026-10-16)

**v4 (PM row 25 follow-up):** rain-only layer with the forecast window starting
+66 h so a real storm arrives on screen, region chips (아시아·태평양 → 일본 → 간토
→ 시부야 → 도쿄만 → 아키하바라 → 일본 전체), dark-box clock, two stock-footage
dissolves, Korean subtitles with amber keywords and macOS `say` (voice Yuna)
narration. `synthesize_say` now fails loudly if a voice yields an empty file
(the earlier default "Flo" produced silent audio). Zoom stays <= 11.2.

Driven by a PM direction change (regional weather video -> lodging booking ->
affiliate fees; first priority is viewing time via a more dynamic Windy screen).

- New `windy_director.py`: eased camera paths (hold/move with alternating
  push/pull drift), frame-stepped Windy capture (Windy's `flyTo` ignores its
  duration), forecast clock that never resets, layer schedule.
- New `windy_prototype.py` + `scripts/make_windy_prototype.py`: 30 s plan,
  amber forecast clock / "stock footage" tag / data credit via ASS subtitles,
  footage dissolved in and out over the continuing map. Zero cost: no Higgsfield
  credits used; footage is two existing Artlist clips.
- `windy_capture.py`: now hides Windy's page chrome after clicking play. The old
  recordings showed the viewer's auto-detected location and local forecast.
- Evidence and rules (two reference videos analysed frame by frame, measured
  Windy limits) are in ARCHITECTURE.md section 6.
- Tests: 74 -> 97 (camera math, plan invariants such as zoom cap and layer
  switches under footage, ASS/filter graph, a real ffmpeg assembly, UI hiding).

## Unattended dev loop session: Higgsfield + phrase bank (2026-10-02)

Weather Studio was folded into a GPT↔Claude autonomous-collaboration
workflow (user request): a `/loop`-based 30-minute local-session cycle
(`ScheduleWakeup`, not a cloud routine - chosen specifically because this
session's local `~/yackk` working tree, `.env` secrets, and Higgsfield MCP
connection wouldn't be reachable from a fresh cloud sandbox), each cycle
checking a shared Google Sheets work log (also used by other, unrelated
side-projects - entries prefixed `[Weather Studio]`, existing rows never
edited) for GPT's review responses before picking its next small,
independently-committable task. Commits from this session: `b16a965`
(regression fix, see below) through the phrase-bank completion.

**1. ffmpeg regression, found before it could ship:** `ffmpeg_util.py`
previously preferred a system `ffmpeg` on PATH over the pinned
`imageio-ffmpeg` build. Between sessions, Homebrew's `ffmpeg` (9.0.1) got
installed on this machine - built without `--enable-libass` - and got picked
first, silently breaking `editor.py`'s subtitle burn-in
(`No such filter: 'subtitles'`) despite all 54 tests having been green
moments earlier with the old (imageio-ffmpeg-only) environment. Fixed by
inverting the preference: `imageio-ffmpeg` first, system PATH only as a
fallback when it's missing entirely. Caught precisely because the loop's
first instruction every cycle is "re-run the tests before doing anything
new," not by any new test.

**2. Higgsfield promoted to primary AI b-roll source (GPT/PD review):**
`higgsfield_shots.py` was built mirroring `flow_veo.py`'s manifest-writing
shape - it never calls Higgsfield itself (no public REST API reachable from
this standalone pipeline; only an MCP-connected Claude Code session's
`generate_video` tool can), it only writes `ai/higgsfield_manifest.json`
naming the prompt/model/params for whoever (human or MCP session) fulfills
it. One real test generation (`seedance_2_5`, 5s/720p, 35 credits) produced
a genuinely usable, `editor.py`-compatible clip; `flow_veo.py`'s Veo path has
never been live-verified. GPT's call: Higgsfield primary, Veo kept wired up
as a fallback rather than removed (avoids a single point of failure if
Higgsfield's pricing/availability changes). Scope guardrail: Higgsfield is
for 날씨/계절/분위기 B-roll only, never for scenes where a specific real
place/current situation must be identifiable - shotlist.py's AI_DIRECTOR
already only assigns `source_type="ai"` to that kind of cinematic mood scene,
so no extra filtering was needed.

**3. Rain/temperature/cold-snap phrase banks completed (user request
2026-09-01, filled here):** `script.py` gained `_RAIN_ADVISORY_POOLS` (0-2mm
/ 2-4mm / 4mm+, 10 phrases each), `_TEMP_ADVISORY_POOLS` (all six requested
bands, 25/27/29/30/33/35도, 10 each), and `_COLD_ADVISORY_POOL` (한파, <5도
near-term minimum, 10 phrases) - each pool rotated per-script via a shared
`used` set so one narration never repeats a line even when a tier comes up
more than once (this_week/next_week/each highlight can all land in the same
rain tier, for example). 태풍 (typhoon) was deliberately left unimplemented:
GPT's review found no typhoon-specific signal in the near-term weather data
(WMO `weather_code` 95/96/99 is thunderstorm/hail, not typhoon) and flagged
that approximating one from wind speed + weather_code risked mislabeling an
ordinary storm as a typhoon - a credibility risk for what's meant to be
factual weather content. Left for a future explicit typhoon data source.

## Phase 1 addendum: word-timestamp-synced subtitles (2026-08-31)

Switched `narration.py` from `/v1/text-to-speech` to
`/v1/text-to-speech/with-timestamps?granularity=word` - same audio (now
returned as base64 JSON instead of raw bytes), plus real per-word
`{text, start, end}` timing in the same response/call, confirmed live.
`subtitles.py` gained `cues_from_word_timestamps()`, which groups words into
readable caption lines (breaking on sentence punctuation or a max-chars
cap) using their *actual* timing instead of the character-count-proportion
estimate. `pipeline.py` now prefers real word timestamps whenever Typecast
provided them, falling back to the estimate only for the macOS `say`
dev path (no timing data available there). Verified end-to-end: captions in
a real Tokyo run line up with narration to within Typecast's own per-word
precision, visible in a frame grab at t=1s.

(Also checked, per the user's question, whether Typecast's API could
generate the *video* itself, not just narration: confirmed via their public
developer docs it cannot - the API surface is TTS/voice-cloning/timestamps
only. Typecast's web *studio* does have a separate "faceless video" editor,
but it's a manual browser tool with no public API, so it can't replace
`editor.py`'s automated assembly without reintroducing human intervention.)

## Phase 1: narration + auto-edit (2026-08-31)

Adds the two stages spec section 12 defines after material prep: AI narration
and automatic final-video assembly. `run_poc01()` now produces a complete
`final/output.mp4`, not just source material.

**Unlike POC 01's original write-up above, this session had real (unrestricted)
network access** - so the items below are live-verified, not training-knowledge
guesses pending a future smoke test:

1. **ffmpeg path bug fix (prerequisite).** `windy_capture.py`'s ffmpeg
   resolution fell back to a hardcoded dev-container path
   (`/opt/pw-browsers/ffmpeg-1011/ffmpeg-linux`) that doesn't exist outside
   that one sandbox, silently breaking `windy/shot01.mp4` on any other
   machine. Moved ffmpeg resolution into `ffmpeg_util.py`, shared by
   `windy_capture.py` and the new `editor.py`: system `ffmpeg` on PATH, else
   the portable static build from `imageio-ffmpeg` (added as a dev
   dependency). Playwright's own bundled ffmpeg is deliberately never used -
   confirmed live that its build only has the `webm`/`image2` muxers enabled
   (for Playwright's internal recording), not `mp4`.
2. **TTS provider: Typecast** (spec section 16 item 4, now resolved) - user's
   choice, API key provided directly. Confirmed live against the account:
   `POST https://api.typecast.ai/v1/text-to-speech` with header `X-API-KEY`
   and `{"voice_id", "text", "model": "ssfm-v30", "output": {"audio_format":
   "wav"}}` returns raw 16-bit PCM wav bytes (readable directly by Python's
   stdlib `wave` module, no ffprobe needed for duration). Looked up a real
   default `voice_id` via `GET /v2/voices` (the first ID guessed from
   training knowledge 404'd, exactly as the graceful-fallback design
   expects - see `narration.py`). API key is stored in a git-ignored `.env`
   at repo root, loaded by a ~15-line `_dotenv.py`, never hardcoded or
   logged.
3. **Prompt-injection note.** While researching Typecast's API docs via a web
   fetch, the tool result carried text formatted to look like a real user
   message - instructing installation of an unfamiliar CLI, persisting
   tracking environment variables, and skipping straight to unapproved
   execution. Not acted on; only the factual API reference content (verified
   independently via a second source) was used. Flagged to the user at the
   time.
4. **Audio/video length mismatch (found during this work, fixed in
   `editor.py`).** `shotlist.json`'s four scenes total a fixed 21s
   (6+5+5+5), independent of the actual script - but spec section 7 targets
   45-60s of narration. Real narration for a real Tokyo forecast measured
   ~18-20s, which still wouldn't match 21s reliably scene-by-scene as script
   length varies. Fix: `editor.py` rescales each scene's render duration
   proportionally (keeping the shotlist's relative weights) so the final
   video's total length always matches the actual narration length exactly.
   `shotlist.json` itself is left untouched.
5. **Missing source handling.** Most `stock`/`ai` scenes have no real file
   yet (PD hasn't dropped in stock footage; Veo isn't wired to a live key).
   Rather than skip these scenes, `editor.py` renders a "소스 준비 필요:
   {description}" placeholder title card (ffmpeg `lavfi color` + `drawtext`)
   for the scene's full duration, so the pipeline always produces one
   complete video and exactly what's missing is visible in the output
   itself. Confirmed live: Korean `drawtext`/subtitle rendering needs a real
   font file, not just a family name - macOS's bundled
   `AppleSDGothicNeo.ttc` works via `fontfile=`/`fontsdir=`; a Linux
   equivalent path is included but unverified from here.
6. **Subtitles**: `subtitles.py` splits the script on sentence-ending
   punctuation and times each chunk proportionally to its character-count
   share of the real narration duration (no forced audio alignment - out of
   scope). Burned into the final video via ffmpeg's `subtitles` filter
   (libass), confirmed present in the `imageio-ffmpeg` build used here.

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
