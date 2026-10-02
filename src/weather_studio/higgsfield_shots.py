"""Higgsfield-generated B-roll for shotlist scenes with source_type == "ai"
(spec section 5: "시네마틱 연출, 특이 기상, 스톡에서 구할 수 없는 장면").

Unlike flow_veo.py's Veo integration, Higgsfield has no public REST API this
codebase can call directly - it's only reachable through an MCP connection
available to a Claude Code *session* (the `generate_video` tool, Bytedance
Seedance 2.5 model), not to this standalone Python pipeline when run via
`python scripts/run_poc01.py`. So this module never calls Higgsfield itself;
it writes the same kind of manual-intervention manifest flow_veo.py does,
naming Higgsfield specifically as the fulfillment path, for a human (or an
MCP-connected Claude Code session) to pick up and feed back into ai/.

Live-verified 2026-10-02: `seedance_2_5`, mode=t2v, 5s/720p, cost 35 credits,
prompt "Tokyo clear skyline, cinematic travel footage, golden hour,
atmospheric mood shot, no readable text or logos" produced a genuinely
usable cinematic drone shot (1280x720 h264+aac, playable by editor.py as-is)
- see CHANGELOG.md for the finding.

Scope guardrail (product decision, 2026-10-02 chat): Higgsfield is only for
날씨/계절/분위기/여행 감성 B-roll - never for scenes where a specific real
place or current situation must be identifiable (those stay stock/real
footage only, per the user's explicit source-selection rule: AI output must
never be mistakable for an actual current/real-place shot). shotlist.py's
AI_DIRECTOR already only assigns source_type="ai" to exactly that kind of
cinematic mood scene (e.g. "Tokyo clear skyline, cinematic travel footage,
golden hour"), so no extra filtering is needed here.

NOT YET DECIDED (flagged for GPT/PD review, not resolved unilaterally here):
whether Higgsfield should replace, precede, or sit alongside the
never-live-verified Veo path in flow_veo.py for the "ai" scene slot.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

# Confirmed live 2026-10-02 - see module docstring.
RECOMMENDED_MODEL = "seedance_2_5"
RECOMMENDED_PARAMS: dict[str, Any] = {"mode": "t2v", "duration": 5, "resolution": "720p"}
RECOMMENDED_COST_CREDITS_PER_CLIP = 35


def build_higgsfield_entries(scenes: list[dict[str, Any]], ai_dir: Path) -> list[dict[str, Any]]:
    """One entry per source_type=="ai" scene: prompt/model/params/output_path."""
    ai_dir = Path(ai_dir)
    return [
        {
            "scene_id": scene["scene_id"],
            "prompt": scene["description"],
            "output_path": str(ai_dir / f"{scene['scene_id']}.mp4"),
            "model": RECOMMENDED_MODEL,
            "params": dict(RECOMMENDED_PARAMS),
        }
        for scene in scenes
        if scene["source_type"] == "ai"
    ]


def write_higgsfield_manifest(scenes: list[dict[str, Any]], ai_dir: Path) -> Path | None:
    """Write ai_dir/higgsfield_manifest.json, alongside flow_veo.py's own
    manual_intervention_manifest.json.

    Priority decided by GPT/PD review 2026-10-02 (see CHANGELOG.md, PM 로그
    응답대상:2026-10-02 12:14): Higgsfield is the PRIMARY fulfillment path
    for "ai" scenes - live-verified, unlike flow_veo.py's Veo path, which
    stays wired up as a fallback rather than being removed (avoids a single
    point of failure if Higgsfield pricing/availability changes). Returns
    None (writes nothing) if there are no "ai" scenes left to fill.
    """
    entries = build_higgsfield_entries(scenes, ai_dir)
    if not entries:
        return None

    ai_dir = Path(ai_dir)
    ai_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = ai_dir / "higgsfield_manifest.json"
    manifest = {
        "instructions": (
            "PRIMARY path for these scenes (flow_veo.py's manual_intervention_manifest.json, "
            "if present, is the fallback - Veo has never been live-verified in this project). "
            "Generate each entry's prompt via Higgsfield (model/params given below), "
            "save the result at output_path, then re-run the pipeline to pick it up. "
            "An MCP-connected Claude Code session can call its `generate_video` tool "
            "directly with this exact prompt/model/params - see higgsfield_shots.py."
        ),
        "entries": entries,
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest_path
