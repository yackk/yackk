import base64
import io
import wave

import pytest

from weather_studio import narration


def _fake_wav_bytes(duration_sec: float = 1.0, framerate: int = 22050) -> bytes:
    buf = io.BytesIO()
    n_frames = int(duration_sec * framerate)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(framerate)
        wf.writeframes(b"\x00\x00" * n_frames)
    return buf.getvalue()


class _FakeResponse:
    """Stands in for the timestamped endpoint's response: JSON body with
    base64 audio (`.json()`), not raw bytes (`.content`)."""

    def __init__(self, status_code: int, audio: bytes = b"", words=None, text: str = ""):
        self.status_code = status_code
        self._audio = audio
        self._words = words
        self.text = text or "error"

    def json(self):
        return {"audio": base64.b64encode(self._audio).decode("ascii"), "words": self._words}


def test_no_key_no_say_falls_back_to_manual_required(tmp_path, monkeypatch):
    monkeypatch.delenv("TYPECAST_API_KEY", raising=False)
    monkeypatch.setattr(narration.shutil, "which", lambda name: None)

    result = narration.synthesize_narration("테스트 원고입니다.", tmp_path / "narration.wav")

    assert result["status"] == "manual_required"
    assert not (tmp_path / "narration.wav").exists()
    assert (tmp_path / "manual_intervention_manifest.json").exists()


def test_typecast_failure_falls_back_to_manual_required_when_say_unavailable(tmp_path, monkeypatch):
    monkeypatch.setenv("TYPECAST_API_KEY", "fake-key-for-test")
    monkeypatch.setattr(narration.shutil, "which", lambda name: None)

    def _broken_http_post(*args, **kwargs):
        raise ConnectionError("simulated: no network access to api.typecast.ai")

    result = narration.synthesize_narration(
        "테스트 원고입니다.", tmp_path / "narration.wav", http_post=_broken_http_post
    )

    assert result["status"] == "manual_required"
    assert "ConnectionError" in result["reason"]


def test_typecast_non_200_falls_back(tmp_path, monkeypatch):
    monkeypatch.setenv("TYPECAST_API_KEY", "fake-key-for-test")
    monkeypatch.setattr(narration.shutil, "which", lambda name: None)

    result = narration.synthesize_narration(
        "테스트 원고입니다.",
        tmp_path / "narration.wav",
        http_post=lambda *a, **k: _FakeResponse(401, text="Invalid API key"),
    )

    assert result["status"] == "manual_required"
    assert "401" in result["reason"]


def test_successful_typecast_generation_writes_wav(tmp_path, monkeypatch):
    monkeypatch.setenv("TYPECAST_API_KEY", "fake-key-for-test")

    result = narration.synthesize_narration(
        "테스트 원고입니다.",
        tmp_path / "narration.wav",
        http_post=lambda *a, **k: _FakeResponse(200, audio=_fake_wav_bytes(2.0)),
    )

    assert result["status"] == "generated"
    assert result["method"] == "typecast"
    assert (tmp_path / "narration.wav").exists()
    assert result["duration_sec"] == pytest.approx(2.0, abs=0.05)
    assert "word_timestamps" not in result  # fake response had no words


def test_successful_typecast_generation_includes_word_timestamps(tmp_path, monkeypatch):
    monkeypatch.setenv("TYPECAST_API_KEY", "fake-key-for-test")
    words = [{"text": "테스트", "start": 0.0, "end": 0.5}, {"text": "원고입니다.", "start": 0.5, "end": 1.2}]

    result = narration.synthesize_narration(
        "테스트 원고입니다.",
        tmp_path / "narration.wav",
        http_post=lambda *a, **k: _FakeResponse(200, audio=_fake_wav_bytes(2.0), words=words),
    )

    assert result["status"] == "generated"
    assert result["word_timestamps"] == words


@pytest.mark.skipif(narration.platform.system() != "Darwin", reason="macOS 'say' fallback only")
def test_say_fallback_used_when_typecast_unavailable(tmp_path, monkeypatch):
    monkeypatch.delenv("TYPECAST_API_KEY", raising=False)

    result = narration.synthesize_narration("안녕하세요.", tmp_path / "narration.wav")

    assert result["status"] == "generated_local_dev"
    assert result["method"] == "macos_say"
    assert (tmp_path / "narration.wav").exists()
    assert result["duration_sec"] > 0
