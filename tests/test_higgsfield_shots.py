import json

from weather_studio import higgsfield_shots

_SCENES = [
    {"scene_id": "scene_01", "source_type": "windy", "description": "n/a"},
    {"scene_id": "scene_03", "source_type": "ai", "description": "Tokyo rainy street, cinematic travel footage"},
    {"scene_id": "scene_02", "source_type": "stock", "description": "n/a"},
]


def test_build_higgsfield_entries_only_includes_ai_scenes():
    entries = higgsfield_shots.build_higgsfield_entries(_SCENES, "ai")

    assert len(entries) == 1
    assert entries[0]["scene_id"] == "scene_03"
    assert entries[0]["prompt"] == "Tokyo rainy street, cinematic travel footage"
    assert entries[0]["model"] == higgsfield_shots.RECOMMENDED_MODEL


def test_write_higgsfield_manifest_writes_file(tmp_path):
    manifest_path = higgsfield_shots.write_higgsfield_manifest(_SCENES, tmp_path)

    assert manifest_path == tmp_path / "higgsfield_manifest.json"
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert len(manifest["entries"]) == 1
    assert manifest["entries"][0]["output_path"] == str(tmp_path / "scene_03.mp4")


def test_write_higgsfield_manifest_returns_none_when_no_ai_scenes(tmp_path):
    scenes_without_ai = [s for s in _SCENES if s["source_type"] != "ai"]

    result = higgsfield_shots.write_higgsfield_manifest(scenes_without_ai, tmp_path)

    assert result is None
    assert not (tmp_path / "higgsfield_manifest.json").exists()
