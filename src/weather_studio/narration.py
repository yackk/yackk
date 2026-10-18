"""AI narration audio (spec section 3 "음성(TTS)", section 16 item 4 - now
resolved: Typecast, chosen by the user).

Uses Typecast's **timestamped** endpoint (`POST
https://api.typecast.ai/v1/text-to-speech/with-timestamps?granularity=word`,
header `X-API-KEY`) rather than the plain `/v1/text-to-speech` one: same
audio, plus word-level `{text, start, end}` timing in the same response, so
subtitles.py can build captions synced to the real narration instead of
estimating from character-count proportions. Response is JSON with the audio
embedded as base64 (`data["audio"]`), not raw bytes.

REST call shape confirmed live against the configured account on 2026-08-31:
`GET /v2/voices` was used to look up a real `_DEFAULT_VOICE_ID`, and a real
synthesis call was made end-to-end (see CHANGELOG.md). Re-check if Typecast
changes their API - this still fails gracefully into the fallback chain
below rather than crashing if the shape ever drifts.

Fallback chain, mirroring flow_veo.py's manual-intervention pattern - never
raises for "can't call the real service right now", always returns a status
dict so the pipeline keeps going:

  1. Typecast API, if TYPECAST_API_KEY is configured (.env or real env var).
  2. macOS `say` command - LOCAL DEV/TEST ONLY. Only used when running on
     Darwin with `say` on PATH; flagged in the returned status as
     "generated_local_dev" so it's never mistaken for the real narration in
     output review. Does not work on Linux/CI/production - by design, this
     is a fast way to exercise the rest of the pipeline (subtitles, editing)
     without needing a paid API key configured yet.
  3. Manual-intervention manifest: writes the script text and target path so
     a human can record narration by hand and drop the file in place.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import platform
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Any, Callable, Optional

from . import _dotenv

_dotenv.load()

logger = logging.getLogger(__name__)

_ENV_KEY = "TYPECAST_API_KEY"
_ENV_VOICE_ID = "TYPECAST_VOICE_ID"
# Default voice: "Seohyeon" (female, ssfm-v30), confirmed live against this
# account's `GET /v2/voices` on 2026-08-31. Override with TYPECAST_VOICE_ID
# if the configured account differs. A wrong voice_id fails the API call
# cleanly (404) and this module falls back to the next method rather than
# crashing.
_DEFAULT_VOICE_ID = "tc_69f2e455ea79fd197aa0476f"
_API_URL = "https://api.typecast.ai/v1/text-to-speech/with-timestamps"


def _wav_duration_sec(path: Path) -> float:
    with wave.open(str(path), "rb") as wf:
        return wf.getnframes() / float(wf.getframerate())


def _try_typecast(
    text: str,
    out_path: Path,
    *,
    http_post: Optional[Callable[..., Any]] = None,
) -> dict[str, Any]:
    api_key = os.environ.get(_ENV_KEY)
    if not api_key:
        return {"status": "manual_required", "reason": f"no {_ENV_KEY} configured"}

    try:
        if http_post is not None:
            response = http_post(
                _API_URL,
                api_key=api_key,
                voice_id=os.environ.get(_ENV_VOICE_ID, _DEFAULT_VOICE_ID),
                text=text,
            )
        else:
            import httpx

            response = httpx.post(
                _API_URL,
                headers={"X-API-KEY": api_key},
                params={"granularity": "word"},
                json={
                    "voice_id": os.environ.get(_ENV_VOICE_ID, _DEFAULT_VOICE_ID),
                    "text": text,
                    "model": "ssfm-v30",
                    "output": {"audio_format": "wav"},
                },
                timeout=60.0,
            )
        if response.status_code != 200:
            return {
                "status": "manual_required",
                "reason": f"Typecast API returned {response.status_code}: {response.text[:300]}",
            }

        data = response.json()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(base64.b64decode(data["audio"]))

        result: dict[str, Any] = {"status": "generated", "method": "typecast"}
        if data.get("words"):
            result["word_timestamps"] = data["words"]
        return result

    except Exception as exc:  # noqa: BLE001 - any failure here is a legitimate fallback trigger
        logger.warning("Typecast narration failed: %s", exc)
        return {"status": "manual_required", "reason": f"{type(exc).__name__}: {exc}"}


def _try_macos_say(text: str, out_path: Path) -> dict[str, Any]:
    if platform.system() != "Darwin" or shutil.which("say") is None:
        return {"status": "manual_required", "reason": "macOS 'say' fallback not available on this platform"}

    out_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        result = subprocess.run(
            # LEI16 (16-bit linear PCM): the format Python's stdlib `wave`
            # module can actually read back - `say`'s default WAVE encoding
            # otherwise produces a float format `wave` rejects ("fmt?").
            ["say", "-v", "Yuna", "-o", str(out_path), "--data-format=LEI16@22050", text],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0 or not out_path.exists():
            return {"status": "manual_required", "reason": f"'say' failed (exit {result.returncode}): {result.stderr[-300:]}"}
        return {"status": "generated_local_dev", "method": "macos_say"}
    except Exception as exc:  # noqa: BLE001
        return {"status": "manual_required", "reason": f"{type(exc).__name__}: {exc}"}


def write_manual_intervention_manifest(reason: str, text: str, out_path: Path) -> Path:
    manifest_path = out_path.parent / "manual_intervention_manifest.json"
    manifest = {
        "instructions": (
            "Automated narration was not available. Record narration for the "
            "given text (any TTS service or human voiceover), save it as a "
            ".wav file at output_path, then re-run the pipeline."
        ),
        "reason": reason,
        "text": text,
        "output_path": str(out_path),
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest_path


def synthesize_narration(
    text: str,
    out_path: Path,
    *,
    http_post: Optional[Callable[..., Any]] = None,
) -> dict[str, Any]:
    """Produce narration audio for `text` at `out_path` (wav).

    Returns a status dict, one of:
      - {"status": "generated", "method": "typecast", "output_path": ..., "duration_sec": ...,
         "word_timestamps": [{"text": ..., "start": ..., "end": ...}, ...]}  # word_timestamps
         present whenever Typecast returned them (see subtitles.py, which prefers these over
         its character-count-proportion estimate when available)
      - {"status": "generated_local_dev", "method": "macos_say", "output_path": ..., "duration_sec": ...}
        # no word_timestamps - `say` doesn't provide them
      - {"status": "manual_required", "reason": ..., "output_path": ...}
    Never raises for "not callable right now" cases.
    """
    out_path = Path(out_path)

    result = _try_typecast(text, out_path, http_post=http_post)
    if result["status"] == "manual_required":
        typecast_reason = result["reason"]
        result = _try_macos_say(text, out_path)
        if result["status"] == "manual_required":
            combined_reason = f"typecast: {typecast_reason}; say: {result['reason']}"
            write_manual_intervention_manifest(combined_reason, text, out_path)
            result["reason"] = combined_reason
            result["output_path"] = str(out_path)
            return result

    result["output_path"] = str(out_path)
    result["duration_sec"] = _wav_duration_sec(out_path)
    return result
