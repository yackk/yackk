"""Flow/Veo AI-generated shot acquisition (spec section 10).

Research finding (see CHANGELOG.md for the full write-up and caveats - this
was researched from training knowledge only, since this sandbox's egress
policy blocks general internet access and the finding could not be verified
against live docs; re-verify before relying on it in production):

  - "Flow" (labs.google/flow) is Google's consumer/creator-facing web app for
    directing Veo generations (prompt -> reference -> camera -> motion ->
    duration, matching spec section 10). It is a UI product with no public
    batch/automation API of its own.
  - The underlying Veo model *is* callable programmatically, independent of
    the Flow UI, via the Gemini API (`google-genai` SDK) or Vertex AI, as a
    long-running "generate video" operation you poll for completion. Access
    is account/quota-gated (often behind a paid AI Pro/Ultra tier or an
    allowlist), so it is not guaranteed to be available for every API key.

  => Automated calling is possible in principle by targeting the Veo API
     directly (not by scripting the Flow web app), when the account has
     access. When it doesn't, this module falls back to a manual
     intervention point: it writes out the exact cinematic prompt (already
     produced by shotlist.py) plus the target file path, so a human opens
     Flow, generates the clip by hand, and drops the file at that path for
     the pipeline to pick up on a later run.

This module intentionally never calls a real Google API unless credentials
are configured (`GEMINI_API_KEY` / `GOOGLE_API_KEY` env var) *and* the
optional `google-genai` package is installed - neither is available in this
sandbox, so the "generated" path is exercised only in tests via dependency
injection (`client_factory`), not against a live endpoint.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)

_ENV_KEYS = ("GEMINI_API_KEY", "GOOGLE_API_KEY")


def _find_api_key() -> Optional[str]:
    for key in _ENV_KEYS:
        value = os.environ.get(key)
        if value:
            return value
    return None


def attempt_veo_generation(
    prompt: str,
    output_path: Path,
    *,
    client_factory: Optional[Callable[[str], Any]] = None,
) -> dict[str, Any]:
    """Try to generate a Veo clip for `prompt`, saving it to `output_path`.

    Returns a status dict, one of:
      - {"status": "generated", "output_path": ..., "prompt": ...}
      - {"status": "manual_required", "reason": ..., "prompt": ..., "output_path": ...}
    Never raises for "this isn't callable right now" cases (missing key,
    missing package, API error) - those are all legitimate manual-fallback
    triggers, not bugs.
    """
    output_path = Path(output_path)
    api_key = _find_api_key()
    if not api_key:
        return {
            "status": "manual_required",
            "reason": "no GEMINI_API_KEY/GOOGLE_API_KEY configured",
            "prompt": prompt,
            "output_path": str(output_path),
        }

    try:
        if client_factory is not None:
            client = client_factory(api_key)
        else:
            from google import genai  # optional dependency - see pyproject [veo] extra

            client = genai.Client(api_key=api_key)

        # NOTE: the exact call shape (model name, operation polling) tracks the
        # google-genai SDK's video-generation API as of training knowledge and
        # has not been exercised against a live account in this sandbox.
        operation = client.models.generate_videos(
            model="veo-3.0-generate-preview",
            prompt=prompt,
        )
        video_bytes = client.operations.wait_and_get_bytes(operation)  # pragma: no cover - illustrative only

        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(video_bytes)
        return {"status": "generated", "output_path": str(output_path), "prompt": prompt}

    except ImportError:
        return {
            "status": "manual_required",
            "reason": "google-genai package not installed (pip install weather-studio[veo])",
            "prompt": prompt,
            "output_path": str(output_path),
        }
    except Exception as exc:  # noqa: BLE001 - any API failure falls back to manual, doesn't crash the pipeline
        logger.warning("Veo generation failed for prompt %r: %s", prompt, exc)
        return {
            "status": "manual_required",
            "reason": f"{type(exc).__name__}: {exc}",
            "prompt": prompt,
            "output_path": str(output_path),
        }


def generate_ai_shots(
    shotlist: dict[str, Any],
    ai_dir: Path,
    *,
    client_factory: Optional[Callable[[str], Any]] = None,
) -> list[dict[str, Any]]:
    """Run attempt_veo_generation for every `source_type == "ai"` scene."""
    ai_dir = Path(ai_dir)
    ai_dir.mkdir(parents=True, exist_ok=True)

    results = []
    for scene in shotlist["scenes"]:
        if scene["source_type"] != "ai":
            continue
        target = ai_dir / f"{scene['scene_id']}.mp4"
        result = attempt_veo_generation(scene["description"], target, client_factory=client_factory)
        result["scene_id"] = scene["scene_id"]
        results.append(result)

    manual_entries = [r for r in results if r["status"] == "manual_required"]
    if manual_entries:
        write_manual_intervention_manifest(manual_entries, ai_dir)

    return results


def write_manual_intervention_manifest(entries: list[dict[str, Any]], ai_dir: Path) -> Path:
    manifest_path = Path(ai_dir) / "manual_intervention_manifest.json"
    manifest = {
        "instructions": (
            "FALLBACK path (GPT/PD review 2026-10-02: Higgsfield is now primary for "
            "these scenes - try ai/higgsfield_manifest.json first, if present). Veo "
            "API generation was not available for these shots. Open Flow "
            "(labs.google/flow), generate each clip using the given prompt, "
            "and save the result at the given output_path. Re-run the "
            "pipeline afterward to pick up the files."
        ),
        "entries": entries,
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest_path
