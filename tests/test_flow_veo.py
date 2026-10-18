import os

import pytest

from weather_studio.flow_veo import attempt_veo_generation, generate_ai_shots, write_manual_intervention_manifest


def test_no_api_key_returns_manual_required(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)

    result = attempt_veo_generation("Tokyo rainy street, cinematic travel footage", tmp_path / "scene_03.mp4")

    assert result["status"] == "manual_required"
    assert "GEMINI_API_KEY" in result["reason"] or "GOOGLE_API_KEY" in result["reason"]
    assert not (tmp_path / "scene_03.mp4").exists()


def test_client_failure_falls_back_to_manual_required(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key-for-test")

    def _broken_client_factory(api_key):
        raise ConnectionError("simulated: no network access to generativelanguage.googleapis.com")

    result = attempt_veo_generation(
        "Tokyo rainy street, cinematic travel footage",
        tmp_path / "scene_03.mp4",
        client_factory=_broken_client_factory,
    )

    assert result["status"] == "manual_required"
    assert "ConnectionError" in result["reason"]


def test_successful_generation_writes_file(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key-for-test")

    class _FakeOperation:
        pass

    class _FakeOperations:
        def wait_and_get_bytes(self, operation):
            return b"fake-mp4-bytes"

    class _FakeModels:
        def generate_videos(self, model, prompt):
            return _FakeOperation()

    class _FakeClient:
        def __init__(self):
            self.models = _FakeModels()
            self.operations = _FakeOperations()

    result = attempt_veo_generation(
        "Tokyo rainy street, cinematic travel footage",
        tmp_path / "scene_03.mp4",
        client_factory=lambda api_key: _FakeClient(),
    )

    assert result["status"] == "generated"
    assert (tmp_path / "scene_03.mp4").read_bytes() == b"fake-mp4-bytes"


def test_generate_ai_shots_writes_manifest_when_all_manual(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)

    shotlist = {
        "scenes": [
            {"scene_id": "scene_01", "source_type": "windy", "description": "n/a"},
            {"scene_id": "scene_03", "source_type": "ai", "description": "Tokyo rainy street, cinematic"},
        ]
    }

    results = generate_ai_shots(shotlist, tmp_path)

    assert len(results) == 1
    assert results[0]["scene_id"] == "scene_03"
    assert results[0]["status"] == "manual_required"

    manifest_path = tmp_path / "manual_intervention_manifest.json"
    assert manifest_path.exists()
