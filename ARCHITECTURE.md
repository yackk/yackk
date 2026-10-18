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
  narration.py           # TTS narration: Typecast API (with word timestamps) -> macOS `say` dev fallback -> manual manifest
  subtitles.py            # captions.srt: real word timestamps when available, else proportional estimate
  editor.py                # final auto-edit: rescale scene durations, placeholder cards, ffmpeg assembly
  higgsfield_shots.py       # Higgsfield manifest for "ai" scenes - PRIMARY AI b-roll source (see §3)
  attractions.py             # Google Places API restaurant/attraction picks (rating/review count only) - built, not yet wired into pipeline.py (no API key configured)
  ffmpeg_util.py            # shared ffmpeg binary resolution (imageio-ffmpeg -> system PATH) + duration probing
  _dotenv.py                # minimal .env loader (TYPECAST_API_KEY etc, never committed)
  pipeline.py                 # orchestrates all of the above into run_poc01()
  data/offline_tokyo.json  # bundled offline weather sample (see CHANGELOG.md)
scripts/run_poc01.py    # CLI entrypoint
fixtures/windy_mock.html  # local stand-in for windy.com, used by tests (see CHANGELOG.md)
tests/                  # pytest suite, one file per module + one pipeline integration test
```

## 3. Data flow (POC 01 + phase 1/1.5: narration/editing, extended forecast)

```
city="Tokyo"
  -> weather.py:fetch_weather()        -> weather.json  (near-term block + daily[15] + periods: this_week/next_week/highlights)
  -> script.py:generate_script()       -> script.txt  (이번주/다음주/하이라이트, phrase-bank advisories - see §3a)
  -> shotlist.py:generate_shotlist()   -> shotlist.json  (original 4 scenes + period scenes, assigns source_type per AI_DIRECTOR rules)
  -> windy_capture.py:capture_windy_video()  -> windy/shot01.mp4 (+ capture_status.json)
  -> stock_tagger.py:scan_stock_folder()     -> stock/ registered into SQLite (no download)
  -> flow_veo.py:generate_ai_shots()         -> ai/{scene_id}.mp4 or manual_intervention_manifest.json (fallback)
  -> higgsfield_shots.py:write_higgsfield_manifest() -> ai/higgsfield_manifest.json (PRIMARY, for scenes flow_veo didn't fill)
  -> narration.py:synthesize_narration()     -> narration.wav (+ word-level timestamps when Typecast provides them)
  -> subtitles.py:write_captions_srt()       -> captions.srt (from word timestamps, else proportional estimate)
  -> editor.py:assemble_final_video()        -> final/output.mp4 (+ assembly_status.json)
```

`editor.py` is where the pieces above actually get reconciled: shotlist.json's
scene durations are proportionally rescaled to match narration.wav's real
length (they don't track it natively — see CHANGELOG.md), and any scene whose
planned source file isn't on disk yet (stock footage not supplied, an AI clip
not generated) gets a "소스 준비 필요" placeholder card instead of being
skipped, so the pipeline always produces one complete video. `ai/{scene_id}.mp4`
works the same regardless of which fulfillment path produced it (Veo, a
human following a manifest, or Higgsfield) — same filename convention either
way, so `editor.py` needs no source-specific branching.

**Higgsfield priority decision (GPT/PD review, 2026-10-02):** Higgsfield is
the primary "ai"-scene source - live-verified (real generation, output
directly usable by `editor.py`), unlike `flow_veo.py`'s Veo path, which has
never been live-tested. Veo stays wired up as a fallback rather than being
removed. Neither module can call its respective service from this standalone
pipeline directly: Veo needs a `GEMINI_API_KEY` that isn't configured,
Higgsfield has no public REST API (only reachable via an MCP-connected
Claude Code session) - both just write a manifest for later/manual
fulfillment.

**script.py's phrase bank** (user request 2026-09-01, filled across several
installments 2026-10-02): `_RAIN_ADVISORY_POOLS` (3 rain-intensity tiers),
`_TEMP_ADVISORY_POOLS` (6 temperature bands, 25-35도), `_COLD_ADVISORY_POOL`
(한파, <5도 near-term minimum) - 10 phrases each, rotated per-script via a
shared `used` set so one narration never repeats a line. 태풍 is
intentionally unimplemented: no typhoon-specific signal exists in the
near-term weather data (GPT/PD review flagged the risk of mislabeling an
ordinary storm as a typhoon from wind+weather_code alone).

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
   working automatically end to end. (Superseded in priority by Higgsfield
   as of 2026-10-02 - see §3 - but the Veo path itself is unchanged/still
   unverified.)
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
6. **`ffmpeg_util.resolve_ffmpeg()` prefers `imageio-ffmpeg` over system
   PATH ffmpeg, not the other way around** (inverted 2026-10-02 from the
   original version of this module). Found via a real regression: installing
   Homebrew's `ffmpeg` (9.0.1, built without `--enable-libass`) between
   sessions caused it to be picked over the known-good pinned build,
   silently breaking `editor.py`'s subtitle burn-in ("No such filter:
   'subtitles'") with all tests still green beforehand. If this trips again
   on a different machine, check `ffmpeg -version`'s configure line for
   `--enable-libass`/`--enable-libx264` before assuming the code is at fault.
7. **`attractions.py` (Google Places API) is unverified against a real
   key.** The request/response shape (`POST
   https://places.googleapis.com/v1/places:searchText`, `X-Goog-Api-Key` /
   `X-Goog-FieldMask` headers) is from Google's public API reference docs,
   not a live-tested call - same "verify on first real run" posture as
   `flow_veo.py`'s Veo integration. Not wired into `pipeline.py` yet; no
   `GOOGLE_PLACES_API_KEY` has been configured.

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
- `higgsfield_shots.py` needs no network (it only ever writes a manifest,
  never calls Higgsfield) and is tested directly; a test also confirms
  `editor.py` picks up a file at the exact path the manifest names.
- `attractions.py` accepts an injectable `http_post`; tests cover no-key,
  API-failure, and successful-pick paths without calling a real Google
  endpoint. The one real Higgsfield generation call made so far (2026-10-02,
  confirming the pipeline is viable at all) was done manually from an
  MCP-connected session, not from these tests.

## 6. Windy motion rules (prototype, 2026-10-16)

Direction (user + PM, 2026-10-16): the revenue path is regional weather video
-> regional lodging search/booking -> affiliate fees, so the immediate priority
is viewing time. Keep Windy's information legible, but make the flat map feel
dynamic. `windy_director.py` (camera path + frame-stepped capture) and
`windy_prototype.py` (plan, overlay text, assembly) implement the rules below;
`scripts/make_windy_prototype.py` renders the 30 s prototype.

**Measured Windy control surface** (live, 2026-10-16): `W.map.map.setView(...,
{animate:false})` accepts fractional zoom; `W.map.map.flyTo` ignores its
duration and jumps; `W.store.set('timestamp'|'overlay', ...)` works. Smooth
motion therefore has to be rendered frame by frame (set camera + forecast time,
screenshot, encode); the old real-time recorder cannot do it. Every non-map
element of Windy's page is a direct child of `<body>` and is hidden for capture
(its search box shows the viewer's auto-detected location - never ship it).

**Reference A - flat 2D motion graphics (Ai-Con Lab, 4:58-5:26).** Backdrop,
mascot and subtitle bar persist across every change; only the content layer
moves. Old content leaves and new content enters along the same vector within
0.5-0.75 s and settles with an ease-out. Rhythm is hold (5-8 s, only the data
animates) -> short fast move -> hold. Palette: beige paper + deep navy with one
orange accent (mascot) and yellow keyword highlights in the subtitles. Roles:
mascot = identity/anchor, panels and charts = information that enters and exits.

**Reference B - 3D-looking explainer (신비한 건축사전).** Almost never still
(3.7 % of sampled frames are near-static, 68 % change fast; ~1 hard-cut peak
every 3.4 s). Continuity comes from physical connection instead of cutting
away: the camera travels through space linking two locations by a shared
object (pipe -> sink -> pipe) or a fixed centre anchor (a circular opening held
at screen centre while the contents move), and each shot is a slow dolly. Scale
climbs a ladder (droplet -> pipe -> building -> street -> skyline -> microscopic)
so every shot looks different. Palette: ~60 % of frames near-neutral grey;
among coloured frames 68 % warm (one amber/orange accent = the story object),
23 % cool blue reserved for night/underground contrast; subtitles white with a
dark outline at bottom centre. No decorative graphics - the protagonist object
carries the colour and the continuity.

**Rule 1 - anchor-locked continuous travel.** One unbroken Windy session; the
map, weather layer and forecast clock never restart. Every shot change is a
camera move to or from a fixed anchor (Tokyo). Stock footage never hard-cuts in:
it dissolves in while the map is still diving, starts pushed in and keeps
pushing, and dissolves out while the camera pulls away.

**Rule 2 - never-still rhythm.** Holds are short and always drifting (push and
pull alternate shot to shot); moves are eased 1-1.6 s; scale changes by at
least ~1 zoom level every shot; forecast time flows linearly the whole video.

**Colour.** Windy's grey basemap and blue rain layer stay untouched; the only
added colour is one amber accent (forecast clock). Footage is tagged "참고 영상
(스톡) · 현재 날씨 아님" so it is never mistaken for current conditions.

**Measured Windy quirks that shaped the prototype** (2026-10-16): the basemap
flips from dark grey to a bright street map between zoom 11.2 and 11.6
(`MAX_SAFE_ZOOM = 11.2`); a layer switch changes the whole frame in one frame
(a camera move does not hide it, so switches are placed under opaque footage);
rain interpolates smoothly between forecast steps but temperature is stepped
every 3 forecast hours (a visible colour pop about every 2 s at 1.5 h/s); the
wide shots have rich rain but Kanto is empty this week, hence the temperature
layer for the regional section.

**Prototype result.** `output/windy_motion_prototype/2026-10-16-v3/prototype_30s.mp4`
(1920x1080, 30 fps, 30.03 s, 901 frames, 0 frozen frames, ~4.4 min to render).
Old recorder for comparison (`before_old_capture.mp4`): ~0.2 mean frame diff per
second (near-static) and the full Windy UI including the viewer's detected
location; new: 1-3 on moves, ~0.1-0.2 only on short holds, UI fully hidden.

**Not solved yet.** (1) Camera work costs ~0.3 s/frame at 1080p. (2) Layer
changes cannot be cross-faded inside Windy; next step is rendering two layer
passes and cross-fading in ffmpeg, and picking layers that interpolate. (3) The
temperature layer is full-frame saturated yellow/orange/green, which breaks the
"neutral + one accent" palette and lowers contrast of the amber clock; the
amber accent is only clean on the grey/rain shots. (4) The stock clips carry an
Artlist watermark (preview files) - replace with licensed files before any
publishing. (5) Windy's terms on automated capture are unreviewed (spec 16-2).
(6) No narration or captions in the prototype.

**Windy terms review (2026-10-16, from Windy's General Terms of Use; read via a
summarising fetch, so confirm the exact wording before relying on it).**
- 4.6 lists "crawling ... or otherwise using any automated means" as misuse -
  driving the site with a headless browser is automated access, even though the
  prototype is a single short session. Highest-risk point, still open.
- Section 8 explicitly allows screenshots/video/GIFs of Windy visualizations in
  video productions, commercial or non-commercial (8.1, 8.6.1), but 8.5 excludes
  the weather *radar* overlay and webcam images (we use the model *rain* layer,
  not radar - keep it that way), 8.4.3 forbids modifying the visualization beyond
  scaling (we hide Windy's UI chrome and overlay our own text), and 8.7.2 bars
  promotional/advertising use unless arranged with Windy in advance - the
  lodging-affiliate goal likely counts, so ask Windy before launch.
- 8.4.1 requires a source credit ("Source: Windy.com", logo preferred); our
  small credit line is the minimum and the logo is currently hidden.
- 8.3: Windy can revoke permission at any time.
